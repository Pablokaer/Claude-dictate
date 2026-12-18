import time

import numpy as np
import pytest

from claude_dictate import config as config_mod
from claude_dictate.claude_formatter import ClaudeError
from claude_dictate.engine import IDLE, PROCESSING, RECORDING, Engine
from claude_dictate.history import History


class FakeRecorder:
    def __init__(self, seconds=1.0):
        self.recording = False
        self.seconds = seconds
        self.sample_rate = 16000
        self.device = None
        self.level = 0.0

    def start(self):
        self.recording = True

    def stop(self):
        self.recording = False
        return np.zeros(int(16000 * self.seconds), np.float32)


class FakeHotkeys:
    def __init__(self):
        self.bindings = {}
        self.pressed = set()
        self.temp = []

    def set_bindings(self, b):
        self.bindings = {k: v for k, v in b.items() if v[0]}
        return {}

    def is_pressed(self, hk):
        return hk in self.pressed

    def add_temporary(self, hk, cb):
        self.temp.append((hk, cb))
        return len(self.temp)

    def remove(self, h):
        pass

    def shutdown(self):
        pass

    def capture(self):
        return "ctrl+shift+x"


class FakeTranscriber:
    def __init__(self, text="um teste"):
        self.text, self.calls, self.cfg = text, [], None
        self.device = "cpu"
        self.sizes = []

    def ensure_loaded(self):
        pass

    def transcribe(self, audio, language=None, translate=False, on_segment=None, previous_text=""):
        self.calls.append({"language": language, "translate": translate})
        self.sizes.append(getattr(audio, "size", 0))
        return self.text


class FakeCtx:
    def __init__(self, app="code.exe", selection="texto selecionado"):
        self.app, self.selection = app, selection

    def foreground_app(self):
        return self.app, "Window"

    def read_clipboard(self):
        return "clip"

    def copy_selection(self):
        return self.selection


@pytest.fixture
def make_engine(tmp_path):
    engines = []

    def factory(formatter=None, text="um teste", app="code.exe", smart_skip=False, session_starter=None,
                recorder=None, transcriber=None, **cfg_overrides):
        cfg = config_mod.load_config(tmp_path / "none.json")
        cfg.update(sounds=False, notifications=True, **cfg_overrides)
        cfg["modes"]["clean"]["smart_skip"] = smart_skip
        pasted, events = [], []
        eng = Engine(
            cfg, lambda ev, **d: events.append((ev, d)),
            recorder=recorder or FakeRecorder(), transcriber=transcriber or FakeTranscriber(text),
            hotkeys=FakeHotkeys(), history=History(tmp_path / "hist"),
            formatter=formatter or (lambda t, p, c, **k: f"[{k['kind']}] {t}"),
            inserter=lambda t, m, r, e: pasted.append((t, e)), ctx=FakeCtx(app), persist=False,
            session_starter=session_starter,
        )
        eng.start(load_model=False)
        eng.pasted, eng.events = pasted, events
        engines.append(eng)
        return eng

    yield factory
    for e in engines:
        e.shutdown()


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def press(eng, hotkey="ctrl+space", mode=None, hold=0.0):
    eng.hotkeys.pressed.add(hotkey)
    eng._on_trigger(hotkey, mode)
    time.sleep(hold)
    eng.hotkeys.pressed.discard(hotkey)
    assert wait_for(lambda: not eng._latched)
    time.sleep(0.05)


def test_toggle_records_then_pastes(make_engine):
    eng = make_engine(mode="clean")
    press(eng)
    assert eng.state == RECORDING
    press(eng)
    assert wait_for(lambda: eng.pasted)
    assert eng.pasted[-1] == ("[dictation] um teste", False)
    assert wait_for(lambda: eng.state == IDLE)
    assert eng.history.last()["final"] == "[dictation] um teste"


def test_key_repeat_is_ignored(make_engine):
    eng = make_engine()
    eng.hotkeys.pressed.add("ctrl+space")
    for _ in range(5):  # auto-repeat
        eng._on_trigger("ctrl+space", None)
    time.sleep(0.1)
    assert eng.state == RECORDING
    eng.hotkeys.pressed.clear()
    assert wait_for(lambda: not eng._latched)


def test_hold_mode_stops_on_release(make_engine):
    eng = make_engine(record_behavior="hold")
    press(eng, hold=0.2)
    assert wait_for(lambda: eng.pasted)


def test_hybrid_tap_toggles_and_hold_releases(make_engine):
    eng = make_engine(record_behavior="hybrid", hybrid_hold_ms=150)
    press(eng, hold=0.0)
    assert eng.state == RECORDING  # short tap keeps recording
    press(eng)
    assert wait_for(lambda: len(eng.pasted) == 1)
    assert wait_for(lambda: eng.state == IDLE)
    press(eng, hold=0.3)  # long hold: stops when released
    assert wait_for(lambda: len(eng.pasted) == 2)


def test_voice_mode_skips_claude_and_applies_replacements(make_engine):
    eng = make_engine(mode="voice", text="usei o cloud code hoje",
                      replacements=[{"from": "cloud code", "to": "Claude Code"}])
    press(eng); press(eng)
    assert wait_for(lambda: eng.pasted)
    assert eng.pasted[-1][0] == "usei o Claude Code hoje"


def test_per_mode_hotkey_and_language_and_enter(make_engine):
    eng = make_engine(mode="voice")
    eng.cfg["modes"]["message"].update(hotkey="ctrl+alt+m", press_enter=True, language="en", translate=True)
    eng.register_hotkeys()
    assert any(v[0] == "ctrl+alt+m" for v in eng.hotkeys.bindings.values())
    press(eng, "ctrl+alt+m", "message")
    assert eng.active_mode == "message"
    press(eng, "ctrl+alt+m", "message")
    assert wait_for(lambda: eng.pasted)
    assert eng.pasted[-1][1] is True
    assert eng.transcriber.calls[-1] == {"language": "en", "translate": True}


def test_auto_mode_by_app(make_engine):
    eng = make_engine(mode="clean", app="outlook.exe")
    press(eng)
    assert eng.active_mode == "email"
    eng.cancel()
    assert wait_for(lambda: eng.state == IDLE)


def test_command_mode_uses_selection_and_never_pastes_on_failure(make_engine):
    seen = {}

    def fmt(t, p, c, **k):
        seen.update(k)
        return "Texto formal."

    eng = make_engine(formatter=fmt, mode="edit")
    press(eng); press(eng)
    assert wait_for(lambda: eng.pasted)
    assert seen["kind"] == "command" and seen["context"]["selected_text"] == "texto selecionado"

    def boom(*a, **k):
        raise ClaudeError("limit reached")

    eng2 = make_engine(formatter=boom, mode="edit")
    press(eng2); press(eng2)
    assert wait_for(lambda: eng2.state == IDLE)
    time.sleep(0.05)
    assert eng2.pasted == []
    assert "limit reached" in eng2.history.list()[0]["error"]


def test_dictation_falls_back_to_raw(make_engine):
    def boom(*a, **k):
        raise ClaudeError("offline")

    eng = make_engine(formatter=boom, mode="clean")
    press(eng); press(eng)
    assert wait_for(lambda: eng.pasted)
    assert eng.pasted[-1][0] == "um teste"


def test_too_short_is_ignored_and_cancel(make_engine):
    eng = make_engine()
    eng.recorder.seconds = 0.1
    press(eng); press(eng)
    assert wait_for(lambda: eng.state == IDLE)
    assert eng.pasted == []
    eng.recorder.seconds = 1.0
    press(eng)
    eng.temp_cancel = eng.hotkeys.temp[-1][1]
    eng.temp_cancel()
    assert wait_for(lambda: eng.state == IDLE)
    assert eng.pasted == []


def test_press_during_processing_is_ignored(make_engine):
    def slow(t, p, c, **k):
        time.sleep(0.3)
        return "ok"

    eng = make_engine(formatter=slow, mode="clean")
    press(eng); press(eng)
    assert wait_for(lambda: eng.state == PROCESSING)
    press(eng)  # should not start a new recording
    assert wait_for(lambda: eng.state == IDLE)
    time.sleep(0.1)
    assert eng.state == IDLE and len(eng.pasted) == 1


def test_cycle_mode_paste_last_and_reprocess(make_engine):
    eng = make_engine(mode="voice", keep_audio=True)
    names = list(eng.cfg["modes"])
    eng.cycle_mode()
    assert eng.cfg["mode"] == names[1]
    eng.set_mode("voice")
    press(eng); press(eng)
    assert wait_for(lambda: eng.pasted)
    eng.paste_last()
    assert eng.pasted[-1][0] == "um teste"
    entry = eng.history.last()
    assert entry["audio_path"]
    out = eng.reprocess(entry["id"], "clean")
    assert out == "[dictation] um teste"
    with pytest.raises(ValueError):
        eng.reprocess(entry["id"], "edit")


def test_apply_config_reregisters_hotkeys(make_engine):
    eng = make_engine()
    new = eng.snapshot_config()
    new["hotkey_toggle"] = "ctrl+shift+d"
    eng.apply_config(new)
    assert any(v[0] == "ctrl+shift+d" for v in eng.hotkeys.bindings.values())


def test_history_prune(tmp_path):
    h = History(tmp_path)
    for i in range(5):
        h.add(mode="voice", raw=str(i), final=str(i), audio=np.zeros(1600, np.float32), limit=3)
    rows = h.list()
    assert [r["raw"] for r in rows] == ["4", "3", "2"]
    assert len(list((tmp_path / "recordings").glob("*.wav"))) == 3
    assert h.list("3")[0]["raw"] == "3"
    h.clear()
    assert h.list() == []


def test_processing_watchdog_unsticks(make_engine):
    import threading

    eng = make_engine(mode="clean", claude_timeout_seconds=-119.7)  # watchdog limit = 0.3 s
    block = threading.Event()
    eng.formatter = lambda *a, **k: block.wait(5) or "late"
    press(eng); press(eng)
    assert wait_for(lambda: eng.state == PROCESSING)
    assert wait_for(lambda: eng.state == IDLE, timeout=3)
    assert any("abandoned" in d.get("message", "") for ev, d in eng.events if ev == "notify")
    block.set()


# ---------------------------------------------------------------- 2.2: speed features
from claude_dictate.recorder import Recorder  # noqa: E402


class FeedRecorder(Recorder):
    """The real Recorder buffer, fed by the test instead of a microphone."""

    def start(self):
        self._reset()
        self._stream = object()

    def stop(self):
        self._stream = None
        with self._lock:
            audio = self._buf[: self._n].copy()
            self._n = 0
        return audio

    def feed(self, seconds, loud=True):
        rng = np.random.default_rng(len(str(seconds)))
        n = int(seconds * 16000)
        block = (rng.standard_normal(n) * (0.1 if loud else 0.001)).astype(np.float32)
        for i in range(0, n, 1600):
            self._append(block[i:i + 1600])


class FakeSession:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def test_smart_clean_skips_claude_for_clean_text(make_engine):
    called = []
    eng = make_engine(mode="clean", smart_skip=True, text="verifique o deploy da main",
                      formatter=lambda t, p, c, **k: called.append(t) or "x")
    press(eng); press(eng)
    assert wait_for(lambda: eng.pasted)
    assert eng.pasted[-1][0] == "Verifique o deploy da main."
    assert called == []
    assert wait_for(lambda: eng.history.last() is not None)
    assert eng.history.last()["claude_mode"] == "skipped"


def test_smart_clean_still_uses_claude_for_messy_text(make_engine):
    eng = make_engine(mode="clean", smart_skip=True, text="manda na terça quer dizer na quarta")
    press(eng); press(eng)
    assert wait_for(lambda: eng.pasted)
    assert eng.pasted[-1][0].startswith("[dictation]")
    assert eng.last_timing["claude"] == "cold" and eng.last_timing["claude_reason"] == "self-correction"


def test_prewarmed_session_is_passed_to_claude(make_engine):
    sessions, received = [], []

    def starter(cfg, prompt, kind="dictation", model=None):
        sessions.append(FakeSession())
        return sessions[-1]

    def formatter(t, p, c, session=None, info=None, **k):
        received.append(session)
        info["warm"] = True
        return "ok"

    eng = make_engine(mode="clean", formatter=formatter, session_starter=starter)
    press(eng)
    assert wait_for(lambda: sessions)  # Claude starts while the user is still speaking
    press(eng)
    assert wait_for(lambda: eng.pasted)
    assert received == [sessions[0]]
    assert eng.last_timing["claude"] == "warm"


def test_prewarmed_session_closed_on_cancel_and_skip(make_engine):
    sessions = []

    def starter(cfg, prompt, kind="dictation", model=None):
        sessions.append(FakeSession())
        return sessions[-1]

    eng = make_engine(mode="clean", smart_skip=True, text="texto limpo", session_starter=starter)
    press(eng)
    assert wait_for(lambda: sessions)
    eng.cancel()
    assert wait_for(lambda: sessions[0].closed)
    press(eng); press(eng)  # clean text: Smart Clean skips Claude and closes the warm process
    assert wait_for(lambda: eng.pasted)
    assert wait_for(lambda: len(sessions) == 2 and sessions[1].closed)


def test_voice_mode_does_not_prewarm(make_engine):
    started = []
    eng = make_engine(mode="voice", session_starter=lambda *a, **k: started.append(1))
    press(eng); press(eng)
    assert wait_for(lambda: eng.pasted)
    assert started == []


def test_live_transcription_leaves_only_the_tail(make_engine):
    rec = FeedRecorder()
    tr = FakeTranscriber("parte")
    eng = make_engine(mode="voice", recorder=rec, transcriber=tr, stream_min_chunk_seconds=2.0,
                      stream_max_chunk_seconds=8.0)
    press(eng)
    live = eng._session["live"]
    live.poll = 0.05
    rec.feed(3); rec.feed(0.8, loud=False); rec.feed(3); rec.feed(0.8, loud=False)
    assert wait_for(lambda: live.chunks >= 1, timeout=5)
    rec.feed(1.0)
    press(eng)
    assert wait_for(lambda: eng.pasted)
    total = 3 + 0.8 + 3 + 0.8 + 1.0
    assert tr.sizes[-1] < 3 * 16000, "only the tail is transcribed after stopping"
    assert sum(tr.sizes) <= total * 16000 + 1
    assert eng.last_timing["live_chunks"] >= 1
    assert eng.pasted[-1][0].startswith("parte parte")


def test_auto_stop_after_silence(make_engine):
    rec = FeedRecorder()
    eng = make_engine(mode="voice", recorder=rec, auto_stop_silence_seconds=0.5, stream_transcription=False)
    press(eng)
    rec.feed(1.0)
    rec.feed(1.0, loud=False)
    assert wait_for(lambda: eng.pasted, timeout=4)
    assert any("silence" in d.get("message", "") for ev, d in eng.events if ev == "notify")


def test_timings_are_recorded(make_engine):
    eng = make_engine(mode="clean")
    press(eng); press(eng)
    assert wait_for(lambda: eng.history.last() is not None)
    row = eng.history.last()
    assert row["claude_mode"] == "cold" and row["whisper_seconds"] is not None and row["paste_seconds"] is not None
    assert set(eng.last_timing) >= {"total", "whisper", "claude", "paste", "recorded"}


def test_gives_focus_back_to_the_target_app_before_pasting(make_engine):
    eng = make_engine(mode="clean")
    calls = []
    eng.ctx.focus_token = lambda: 4242
    eng.ctx.refocus = lambda token: calls.append(("refocus", token, list(eng.pasted)))
    press(eng)
    press(eng)
    assert wait_for(lambda: eng.pasted)
    assert calls == [("refocus", 4242, [])]  # before the paste, with the app from when recording started
