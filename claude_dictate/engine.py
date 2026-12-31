"""Dictation engine: hotkeys -> record -> Whisper -> Claude -> paste. UI-agnostic.

The UI subscribes through `emit(event, **data)`. Events:
  state(state, mode, label, stage)   mode_changed(mode, label)   notify(message)
  history_added(id)   model_status(text)   show_settings(tab)   timing(**stages)
"""

from __future__ import annotations

import copy
import inspect
import logging
import queue
from concurrent.futures import Future, ThreadPoolExecutor
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import config as config_mod
from . import context as context_mod
from . import paster, textclean
from .claude_formatter import ClaudeError, format_with_claude, start_session
from .hotkeys import HotkeyManager, pretty
from .live import LiveTranscriber
from .recorder import Recorder
from .transcriber import Transcriber

log = logging.getLogger(__name__)

LOADING, IDLE, RECORDING, PROCESSING = "loading", "idle", "recording", "processing"


def beep(kind: str, enabled: bool = True) -> None:
    if not enabled:
        return
    if sys.platform == "darwin":
        from .macos import play_sound

        play_sound(kind)
        return
    if sys.platform != "win32":
        return
    import winsound

    tones = {"start": [(880, 80)], "stop": [(660, 80)], "done": [(990, 50), (1320, 50)],
             "cancel": [(440, 110)], "error": [(300, 220)], "mode": [(1100, 40)]}

    def play():
        for freq, ms in tones.get(kind, []):
            winsound.Beep(freq, ms)

    threading.Thread(target=play, daemon=True).start()


def _accepts(func, name: str) -> bool:
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


class Engine:
    def __init__(self, cfg: dict[str, Any], emit: Callable[..., None] | None = None, *,
                 recorder=None, transcriber=None, hotkeys=None, history=None,
                 formatter=format_with_claude, inserter=None, ctx=None, persist=True, session_starter=None):
        self.cfg = cfg
        self._emit = emit or (lambda *a, **k: None)
        self.recorder = recorder or Recorder(cfg["sample_rate"], cfg.get("input_device"),
                                             cfg.get("silence_threshold", 0.01))
        self.transcriber = transcriber or Transcriber(cfg, on_fallback=self.notify)
        self.hotkeys = hotkeys or HotkeyManager()
        self.history = history
        self.formatter = formatter
        # Pre-warming spawns the real Claude CLI, so only with the real formatter (not test fakes).
        self.session_starter = session_starter if session_starter is not None else (
            start_session if formatter is format_with_claude else None)
        self._formatter_takes_session = _accepts(formatter, "session")
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="claude-warm")
        self.last_timing: dict[str, Any] = {}
        self.inserter = inserter or paster.insert_text
        self.ctx = ctx or context_mod
        self.persist = persist

        self.state = LOADING
        self.stage = ""
        self.active_mode = cfg["mode"]
        self.last_text = ""
        self.hotkey_errors: dict[str, str] = {}

        self._queue: queue.Queue = queue.Queue()
        self._worker = threading.Thread(target=self._work, name="engine", daemon=True)
        self._latched = False
        self._press_started = False
        self._session: dict[str, Any] = {}
        self._rec_id = 0
        self._cancel_handle = None
        self._stopped = False

    # ------------------------------------------------------------------ helpers
    def emit(self, event: str, **data) -> None:
        try:
            self._emit(event, **data)
        except Exception:  # noqa: BLE001
            log.exception("UI event handler failed")

    def notify(self, message: str) -> None:
        log.info("Notify: %s", message)
        if self.cfg.get("notifications", True):
            self.emit("notify", message=message)

    def mode_spec(self, key: str | None = None) -> dict[str, Any]:
        key = key or self.cfg["mode"]
        return self.cfg["modes"].get(key) or next(iter(self.cfg["modes"].values()))

    def _set_state(self, state: str, stage: str = "") -> None:
        self.state, self.stage = state, stage
        mode = self.active_mode if state in (RECORDING, PROCESSING) else self.cfg["mode"]
        self.emit("state", state=state, mode=mode, label=self.mode_spec(mode)["label"], stage=stage)

    def _submit(self, fn: Callable[[], None]) -> None:
        self._queue.put(fn)

    def _work(self) -> None:
        while not self._stopped:
            fn = self._queue.get()
            if fn is None:
                break
            try:
                fn()
            except Exception:  # noqa: BLE001
                log.exception("Engine task failed")

    # ------------------------------------------------------------------ lifecycle
    def start(self, load_model: bool = True) -> None:
        self._worker.start()
        self.register_hotkeys()
        if load_model:
            threading.Thread(target=self._load_model, daemon=True).start()
        else:
            self._set_state(IDLE)

    def _load_model(self) -> None:
        self._set_state(LOADING, "Loading Whisper model")
        self.emit("model_status", text=f"Loading {self.cfg['whisper_model']}... (first use downloads it)")
        try:
            self.transcriber.ensure_loaded()
            dev = getattr(self.transcriber, "device", "") or ""
            self.emit("model_status", text=f"{self.cfg['whisper_model']} ready on {dev.upper()}")
            self._set_state(IDLE)
            self.notify(f"Ready. Press {pretty(self.cfg['hotkey_toggle'])} to dictate ({self.mode_spec()['label']}).")
        except Exception as exc:  # noqa: BLE001
            log.exception("Model load failed")
            self.emit("model_status", text=f"Failed: {exc}")
            self._set_state(IDLE)
            self.notify(f"Could not load Whisper model: {exc}")

    def apply_config(self, new_cfg: dict[str, Any]) -> None:
        old = self.cfg
        whisper_changed = any(old.get(k) != new_cfg.get(k) for k in
                              ("whisper_model", "whisper_device", "whisper_compute_type"))
        self.cfg = new_cfg
        self.transcriber.cfg = new_cfg
        self.recorder.sample_rate = new_cfg["sample_rate"]
        self.recorder.device = new_cfg.get("input_device")
        if hasattr(self.recorder, "silence_threshold"):
            self.recorder.silence_threshold = new_cfg.get("silence_threshold", 0.01)
        if new_cfg["mode"] not in new_cfg["modes"]:
            new_cfg["mode"] = next(iter(new_cfg["modes"]))
        self.register_hotkeys()
        if whisper_changed and self.state != RECORDING:
            threading.Thread(target=self._load_model, daemon=True).start()
        else:
            self._set_state(self.state, self.stage)

    def shutdown(self) -> None:
        self._stopped = True
        self._queue.put(None)
        self._discard_extras(self._session)
        self._pool.shutdown(wait=False)
        if self.recorder.recording:
            self.recorder.stop()
        self.hotkeys.shutdown()
        if self.history:
            self.history.close()

    # ------------------------------------------------------------------ hotkeys
    def register_hotkeys(self) -> dict[str, str]:
        c = self.cfg
        sup = bool(c.get("suppress_hotkey", True))
        bindings: dict[str, tuple] = {
            "Start/stop dictation": (c.get("hotkey_toggle"), lambda: self._on_trigger(c.get("hotkey_toggle"), None), sup),
            "Next mode": (c.get("hotkey_cycle_mode"), lambda: self._submit(self.cycle_mode), sup),
            "Paste last": (c.get("hotkey_paste_last"), lambda: self._submit(self.paste_last), sup),
            "Improve selected text": (c.get("hotkey_improve_selection"), self.improve_selection, sup),
            "Open settings": (c.get("hotkey_settings"), lambda: self.emit("show_settings", tab="general"), sup),
        }
        for key, spec in c["modes"].items():
            hk = spec.get("hotkey")
            if hk:
                bindings[f"Mode: {spec['label']}"] = (hk, (lambda k=key, h=hk: self._on_trigger(h, k)), sup)
        self.hotkey_errors = self.hotkeys.set_bindings(bindings)
        if self.hotkey_errors:
            self.notify("Hotkey problem: " + "; ".join(self.hotkey_errors.values()))
        return self.hotkey_errors

    def _on_trigger(self, hotkey: str, mode_key: str | None) -> None:
        """Runs on the keyboard hook thread: must return immediately."""
        if self._latched:  # key auto-repeat while held
            return
        self._latched = True
        pressed_at = time.time()
        self._submit(lambda: self._handle_press(mode_key))
        threading.Thread(target=self._watch_release, args=(hotkey, pressed_at), daemon=True).start()

    def _watch_release(self, hotkey: str, pressed_at: float) -> None:
        time.sleep(0.03)
        deadline = pressed_at + self.cfg.get("max_record_seconds", 300) + 5
        while time.time() < deadline and self.hotkeys.is_pressed(hotkey):
            time.sleep(0.02)
        self._latched = False
        held = time.time() - pressed_at
        self._submit(lambda: self._handle_release(held))

    def _handle_press(self, mode_key: str | None) -> None:
        if self.state == IDLE:
            self._press_started = self._start(mode_key)
        elif self.state == RECORDING:
            self._press_started = False
            self._stop()
        elif self.state == LOADING:
            self.notify("Still loading the Whisper model...")
        elif self.state == PROCESSING:
            self.notify("Still processing the last dictation...")

    def _handle_release(self, held_seconds: float) -> None:
        if self.state != RECORDING or not self._press_started:
            return
        behavior = self.cfg.get("record_behavior", "toggle")
        if behavior == "hold" or (behavior == "hybrid" and held_seconds * 1000 >= self.cfg.get("hybrid_hold_ms", 400)):
            self._press_started = False
            self._stop()

    # ------------------------------------------------------------------ public actions (thread-safe)
    def toggle(self) -> None:
        self._submit(lambda: self._handle_press(None))

    def cancel(self) -> None:
        self._submit(self._cancel)

    def set_mode(self, key: str) -> None:
        if key not in self.cfg["modes"]:
            return
        self.cfg["mode"] = key
        if self.persist:
            try:
                config_mod.save_mode(key)
            except Exception:  # noqa: BLE001
                log.warning("Could not save mode", exc_info=True)
        spec = self.mode_spec(key)
        self.emit("mode_changed", mode=key, label=spec["label"])
        if self.state not in (RECORDING, PROCESSING):
            self._set_state(self.state, self.stage)
        beep("mode", self.cfg.get("sounds", True))
        self.notify(f"Mode: {spec['label']}")

    def cycle_mode(self) -> None:
        names = list(self.cfg["modes"])
        cur = self.cfg["mode"]
        nxt = names[(names.index(cur) + 1) % len(names)] if cur in names else names[0]
        self.set_mode(nxt)

    def paste_last(self) -> None:
        text = self.last_text
        if not text and self.history:
            last = self.history.last()
            text = last["final"] if last else ""
        if not text:
            self.notify("Nothing to paste yet")
            return
        self.inserter(text, self.cfg["output_method"], self.cfg["restore_clipboard"], False)

    def improve_selection(self) -> None:
        """Rewrite the selected text (in any app) with improve_selection_mode, Prompt Master by default."""
        self._submit(self._improve_selection)

    def _improve_mode(self) -> str:
        modes = self.cfg["modes"]
        for key in (self.cfg.get("improve_selection_mode"), "prompt"):
            spec = modes.get(key) if key else None
            if spec and spec.get("use_claude") and spec.get("kind", "dictation") == "dictation":
                return key
        return ""

    def _improve_selection(self) -> None:
        if self.state != IDLE:
            self.notify("Finish the current dictation first" if self.state != LOADING
                        else "Still loading the Whisper model...")
            return
        mode = self._improve_mode()
        if not mode:
            self.notify("Pick a mode that uses Claude for 'Improve selected text' in Settings > Shortcuts")
            return
        spec = self.mode_spec(mode)
        app, title = self.ctx.foreground_app()
        focus_token = getattr(self.ctx, "focus_token", None)
        target = focus_token() if focus_token else None
        text = (self.ctx.copy_selection() or "").strip()
        if not text:
            self.notify(f"Select some text first, then press {pretty(self.cfg.get('hotkey_improve_selection'))}")
            return
        self.active_mode = mode
        self._set_state(PROCESSING, "Improving")
        t0 = time.time()
        info: dict[str, Any] = {}
        final, error = "", None
        try:
            context = {"app": app, "window_title": title} if (spec.get("context") or {}).get("app") else None
            final = self.run_mode(text, mode, context, info=info)
            if not final.strip():
                raise RuntimeError("Claude returned nothing")
            refocus = getattr(self.ctx, "refocus", None)
            if refocus and target:
                refocus(target)
            self.inserter(final, self.cfg["output_method"], self.cfg["restore_clipboard"], False)
            self.last_text = final
            beep("done", self.cfg.get("sounds", True))
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
            log.warning("Improve selection failed: %s", exc)
            beep("error", self.cfg.get("sounds", True))
            self.notify(f"Couldn't improve the text (it was left as it was): {exc}")
        finally:
            self._set_state(IDLE)
        self._record_history(mode, {"app": app, "title": title}, text, final, np.zeros(0, np.float32),
                             time.time() - t0, error, {"claude_seconds": info.get("claude_seconds"),
                                                        "claude": info.get("claude")})

    # ------------------------------------------------------------------ recording
    def _pick_mode(self, mode_key: str | None, app: str) -> str:
        if mode_key and mode_key in self.cfg["modes"]:
            return mode_key
        if self.cfg.get("auto_mode_by_app", True) and app:
            for key, spec in self.cfg["modes"].items():
                if app.lower() in [a.lower().strip() for a in spec.get("auto_apps") or []]:
                    return key
        return self.cfg["mode"]

    def _start(self, mode_key: str | None) -> bool:
        app, title = self.ctx.foreground_app()
        mode = self._pick_mode(mode_key, app)
        spec = self.mode_spec(mode)
        session: dict[str, Any] = {"app": app, "title": title, "mode": mode, "clipboard": ""}
        focus_token = getattr(self.ctx, "focus_token", None)
        session["target"] = focus_token() if focus_token else None
        if spec["use_claude"] and spec["context"].get("clipboard"):
            session["clipboard"] = self.ctx.read_clipboard()
        try:
            self.recorder.start()
        except Exception as exc:  # noqa: BLE001
            log.exception("Microphone error")
            self.notify(f"Microphone error: {exc}")
            beep("error", self.cfg.get("sounds", True))
            return False
        self._rec_id += 1
        self._session = session
        self.active_mode = mode
        session["started"] = time.time()
        self._set_state(RECORDING)
        if self.cfg.get("hotkey_cancel"):
            self._cancel_handle = self.hotkeys.add_temporary(self.cfg["hotkey_cancel"], self.cancel)
        beep("start", self.cfg.get("sounds", True))
        self._start_extras(session, spec)
        threading.Thread(target=self._watchdog, args=(self._rec_id,), daemon=True).start()
        return True

    def _start_extras(self, session: dict[str, Any], spec: dict[str, Any]) -> None:
        """While the user speaks: start Claude Code, and transcribe finished sentences."""
        if spec["use_claude"] and self.session_starter is not None:
            session["claude_future"] = self._pool.submit(
                self.session_starter, self.cfg, spec.get("prompt", ""), kind=spec.get("kind", "dictation"),
                model=config_mod.mode_claude_model(self.cfg, spec))
        if self.cfg.get("stream_transcription", True) and hasattr(self.recorder, "audio_since"):
            session["live"] = LiveTranscriber(
                self.recorder,
                lambda audio, previous: self._transcribe(audio, spec, previous_text=previous),
                min_chunk=float(self.cfg.get("stream_min_chunk_seconds", 6.0)),
                max_chunk=float(self.cfg.get("stream_max_chunk_seconds", 25.0)),
                silence=float(self.cfg.get("silence_threshold", 0.01)),
            ).start()

    @staticmethod
    def _close_future(future: Future | None) -> None:
        if future is None:
            return

        def close(f: Future) -> None:
            try:
                sess = f.result()
            except Exception:  # noqa: BLE001
                return
            if sess is not None:
                sess.close()

        future.add_done_callback(close)

    def _discard_extras(self, session: dict[str, Any]) -> None:
        live = session.pop("live", None)
        if live is not None:
            live.cancel()
        self._close_future(session.pop("claude_future", None))

    def _watchdog(self, rec_id: int) -> None:
        limit = self.cfg.get("max_record_seconds", 300)
        quiet_limit = float(self.cfg.get("auto_stop_silence_seconds", 0) or 0)
        started = self._session.get("started", time.time())
        while self.state == RECORDING and self._rec_id == rec_id:
            reason = None
            if time.time() - started > limit:
                reason = "Max recording length reached"
            elif quiet_limit > 0 and hasattr(self.recorder, "seconds_since_voice") \
                    and self.recorder.seconds_since_voice() > quiet_limit:
                reason = f"Stopped after {quiet_limit:.0f}s of silence"
            if reason:
                log.info(reason)
                if "silence" in reason:
                    self.notify(reason)
                self._submit(lambda: self._stop() if self.state == RECORDING and self._rec_id == rec_id else None)
                return
            time.sleep(0.25)

    def _end_recording(self) -> np.ndarray:
        audio = self.recorder.stop()
        self.hotkeys.remove(self._cancel_handle)
        self._cancel_handle = None
        return audio

    def _cancel(self) -> None:
        if self.state != RECORDING:
            return
        self._end_recording()
        self._discard_extras(self._session)
        self._press_started = False
        self._set_state(IDLE)
        beep("cancel", self.cfg.get("sounds", True))
        log.info("Recording cancelled")

    def _stop(self) -> None:
        if self.state != RECORDING:
            return
        audio = self._end_recording()
        beep("stop", self.cfg.get("sounds", True))
        if audio.size < self.cfg.get("min_record_seconds", 0.4) * 16000:
            log.info("Recording too short; ignored")
            self._discard_extras(self._session)
            self._set_state(IDLE)
            return
        self._set_state(PROCESSING, "Transcribing")
        session = dict(self._session)
        session["stopped"] = time.time()
        self._session = {}
        worker = threading.Thread(target=self._process, args=(audio, session), daemon=True)
        worker.start()
        threading.Thread(target=self._processing_watchdog, args=(worker, self._rec_id), daemon=True).start()

    def _processing_watchdog(self, worker: threading.Thread, rec_id: int) -> None:
        """Never stay stuck in 'processing': give up on a dictation that takes far too long."""
        limit = float(self.cfg.get("claude_timeout_seconds", 60)) + 120
        worker.join(limit)
        if worker.is_alive() and self.state == PROCESSING and self._rec_id == rec_id:
            log.error("Dictation still processing after %.0fs; giving up", limit)
            self.notify("That dictation took too long and was abandoned. You can dictate again.")
            self._set_state(IDLE)

    # ------------------------------------------------------------------ processing
    def run_mode(self, raw: str, mode: str, context: dict[str, Any] | None = None, *,
                 session=None, info: dict[str, Any] | None = None, allow_skip: bool = False) -> str:
        """Apply a mode (Smart Clean / Claude + replacements) to an already-transcribed text.
        `session`: a pre-warmed Claude process (used or closed here). `info` receives
        claude = off | skipped | warm | cold, and claude_seconds."""
        spec = self.mode_spec(mode)
        info = {} if info is None else info
        info.setdefault("claude", "off")
        reps = self.cfg.get("replacements")
        text = paster.apply_replacements(raw, reps)
        if not spec["use_claude"]:
            if session is not None:
                session.close()
            return text
        if allow_skip and spec.get("smart_skip") and spec.get("kind", "dictation") == "dictation":
            need, why = textclean.needs_claude(text, int(self.cfg.get("smart_skip_max_chars", 300)))
            info["claude_reason"] = why
            if not need:
                if session is not None:
                    session.close()
                info["claude"] = "skipped"
                return textclean.light_clean(text)
        kwargs: dict[str, Any] = dict(context=context, kind=spec.get("kind", "dictation"),
                                      model=config_mod.mode_claude_model(self.cfg, spec))
        claude_info: dict[str, Any] = {}
        if self._formatter_takes_session:
            kwargs.update(session=session, info=claude_info)
        elif session is not None:
            session.close()
        t0 = time.time()
        text = self.formatter(text, spec.get("prompt", ""), self.cfg, **kwargs)
        info["claude_seconds"] = time.time() - t0
        info["claude"] = "warm" if claude_info.get("warm") else "cold"
        return paster.apply_replacements(text, reps)

    def _transcribe(self, audio, spec, on_segment=None, previous_text: str = "") -> str:
        kwargs: dict[str, Any] = dict(language=config_mod.mode_language(self.cfg, spec),
                                      translate=bool(spec.get("translate")), on_segment=on_segment)
        if previous_text:
            kwargs["previous_text"] = previous_text
        return self.transcriber.transcribe(audio, **kwargs)

    @staticmethod
    def _take_session(session: dict[str, Any]):
        future = session.pop("claude_future", None)
        if future is None:
            return None
        try:
            return future.result(timeout=15)
        except Exception as exc:  # noqa: BLE001
            log.warning("Pre-warmed Claude unavailable: %s", exc)
            return None

    def _process(self, audio: np.ndarray, session: dict[str, Any]) -> None:
        mode = session["mode"]
        spec = self.mode_spec(mode)
        stopped = session.get("stopped", time.time())
        raw = final = error = ""
        timing: dict[str, Any] = {"recorded": round(audio.size / 16000.0, 2), "claude": "off"}
        try:
            t0 = time.time()
            live = session.pop("live", None)
            if live is not None:
                raw = live.finish(audio)
                timing["live_chunks"] = live.chunks
            else:
                raw = self._transcribe(audio, spec)
            timing["whisper"] = time.time() - t0
            if not raw:
                self.notify("No speech detected")
                return
            final = raw
            ctx: dict[str, Any] = {}
            if spec["use_claude"]:
                if spec["context"].get("app"):
                    ctx["app"] = session.get("app", "")
                    ctx["window_title"] = session.get("title", "")
                if spec["context"].get("selected_text") or spec.get("kind") == "command":
                    ctx["selected_text"] = self.ctx.copy_selection()
                if spec["context"].get("clipboard"):
                    ctx["clipboard"] = session.get("clipboard", "")
                self._set_state(PROCESSING, "Claude")
            info: dict[str, Any] = {}
            try:
                final = self.run_mode(raw, mode, ctx, session=self._take_session(session), info=info,
                                      allow_skip=True)
            except ClaudeError as exc:
                error = str(exc)
                log.error("Claude failed: %s", exc)
                info["claude"] = "error"
                if spec.get("kind") == "command" or not self.cfg.get("fallback_to_raw_on_error", True):
                    # Never replace a selection with the spoken instruction.
                    self.notify(f"Claude failed, nothing pasted: {exc}"[:250])
                    beep("error", self.cfg.get("sounds", True))
                    final = ""
                    return
                final = paster.apply_replacements(raw, self.cfg.get("replacements"))
                self.notify(f"Claude failed, pasted the raw transcript. {exc}"[:250])
            finally:
                timing["claude"] = info.get("claude", "off")
                timing["claude_seconds"] = info.get("claude_seconds", 0.0)
                if info.get("claude_reason"):
                    timing["claude_reason"] = info["claude_reason"]
            if self.cfg.get("add_trailing_space"):
                final += " "
            self._set_state(PROCESSING, "Pasting")
            t_paste = time.time()
            refocus = getattr(self.ctx, "refocus", None)
            if refocus and session.get("target"):
                refocus(session["target"])
            self.inserter(final, self.cfg["output_method"], self.cfg["restore_clipboard"], bool(spec.get("press_enter")))
            timing["paste"] = time.time() - t_paste
            self.last_text = final
            beep("done", self.cfg.get("sounds", True))
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
            log.exception("Processing failed")
            self.notify(f"Error: {exc}")
            beep("error", self.cfg.get("sounds", True))
        finally:
            self._discard_extras(session)
            timing["total"] = time.time() - stopped
            self._report_timing(timing)
            self._record_history(mode, session, raw, final, audio, timing["total"], error, timing)
            self._set_state(IDLE)

    def _report_timing(self, t: dict[str, Any]) -> None:
        self.last_timing = dict(t)
        claude = t.get("claude", "off")
        claude_txt = {"skipped": f"skipped by Smart Clean ({t.get('claude_reason', 'clean')})",
                      "off": "off", "error": "failed"}.get(
            claude, f"{t.get('claude_seconds', 0):.2f}s ({'pre-warmed' if claude == 'warm' else 'cold start'})")
        live = f", {t['live_chunks']} chunk(s) transcribed while recording" if t.get("live_chunks") else ""
        log.info("Timing: %.2fs after stop = whisper %.2fs + claude %s + paste %.2fs (recorded %.1fs%s)",
                 t.get("total", 0), t.get("whisper", 0), claude_txt, t.get("paste", 0), t.get("recorded", 0), live)
        self.emit("timing", **self.last_timing)

    def _record_history(self, mode, session, raw, final, audio, seconds, error, timing=None) -> None:
        if not self.history or not self.cfg.get("history_enabled", True) or not (raw or error):
            return
        timing = timing or {}
        try:
            entry_id = self.history.add(
                mode=mode, app=session.get("app", ""), window_title=session.get("title", ""),
                raw=raw, final=final, audio_seconds=audio.size / 16000.0, process_seconds=seconds,
                audio=audio if self.cfg.get("keep_audio") else None, error=error,
                limit=int(self.cfg.get("history_limit", 500)),
                whisper_seconds=timing.get("whisper"), claude_seconds=timing.get("claude_seconds"),
                paste_seconds=timing.get("paste"), claude_mode=timing.get("claude"),
            )
            self.emit("history_added", id=entry_id)
        except Exception:  # noqa: BLE001
            log.exception("Could not save history")

    # ------------------------------------------------------------------ used by the Settings window
    def reprocess(self, entry_id: int, mode: str) -> str:
        """Re-run a history entry through another mode. Uses the saved audio when kept."""
        from .history import load_wav

        entry = self.history.get(entry_id) if self.history else None
        if not entry:
            raise ValueError("History entry not found")
        spec = self.mode_spec(mode)
        raw = entry["raw"] or ""
        if entry.get("audio_path") and Path(entry["audio_path"]).exists():
            raw = self._transcribe(load_wav(Path(entry["audio_path"])), spec)
        if spec.get("kind") == "command":
            raise ValueError("Voice-command modes need a live selection; pick a dictation mode")
        final = self.run_mode(raw, mode) if raw else ""
        if self.history and self.cfg.get("history_enabled", True):
            new_id = self.history.add(mode=mode, app=entry.get("app") or "", raw=raw, final=final,
                                      audio_seconds=entry.get("audio_seconds") or 0,
                                      limit=int(self.cfg.get("history_limit", 500)))
            self.emit("history_added", id=new_id)
        return final

    def transcribe_file(self, path: str, mode: str, on_segment=None) -> tuple[str, str]:
        spec = self.mode_spec(mode)
        raw = self._transcribe(path, spec, on_segment=on_segment)
        final = raw
        if raw and spec.get("kind") != "command":
            final = self.run_mode(raw, mode)
        return raw, final

    def snapshot_config(self) -> dict[str, Any]:
        return copy.deepcopy(self.cfg)
