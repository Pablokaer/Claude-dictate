"""Settings page sections: microphone and recording limits."""

from __future__ import annotations

import logging
import time
from tkinter import ttk

from ..widgets import row, section

log = logging.getLogger(__name__)


class MicrophonePage:
    """Mixin for SettingsWindow."""

    # ================================================================== Microphone
    def _sec_microphone(self, b) -> None:
        s = section(b, "Microphone", "Test: speak for 5 seconds. The bar shows your level; the text shows what "
                    "Whisper heard.")
        self.mic_section = s
        r = row(s, "Input device")
        self.mic_combo = ttk.Combobox(r, state="readonly", width=46)
        self.mic_combo.pack(side="left", padx=(0, 6))
        self.mic_combo.bind("<<ComboboxSelected>>", lambda e: self._on_mic())
        ttk.Button(r, text="Refresh", style="Ghost.TButton", command=self._load_mics).pack(side="left")
        self._load_mics()
        self.level_bar = ttk.Progressbar(s, maximum=100, length=520)
        self.level_bar.pack(anchor="w", pady=(4, 6))
        self.mic_out = ttk.Label(s, text="", style="Card.TLabel", wraplength=620, justify="left")
        self.mic_btn = ttk.Button(s, text="Test microphone", command=self._test_mic)
        self.mic_btn.pack(anchor="w")
        self.mic_out.pack(anchor="w", pady=(8, 0))

    def _sec_microphone_advanced(self, a) -> None:
        s = section(a, "Recording limits")
        r = row(s, "Maximum recording length (seconds)", "Recording stops and pastes automatically after this.")
        self.spin(r, "max_record_seconds", 10, 3600, 10)
        r = row(s, "Ignore recordings shorter than (seconds)", "Avoids pasting accidental taps.")
        self.spin(r, "min_record_seconds", 0, 5, 0.1, conv=float)
        r = row(s, "Stop automatically after this much silence (seconds)",
                "Pastes what you said if you forget to stop. 0 = never.")
        self.spin(r, "auto_stop_silence_seconds", 0, 600, 5, conv=float)
        r = row(s, "Silence level", "Input below this level counts as silence. Raise it in a noisy room; "
                "lower it if a quiet voice gets cut off. The test above shows your level.")
        self.spin(r, "silence_threshold", 0.001, 0.2, 0.002, conv=float)

    def _load_mics(self) -> None:
        try:
            from ...recorder import list_input_devices

            devices = list_input_devices()
        except Exception as exc:  # noqa: BLE001
            devices = []
            self.set_status(f"Could not list microphones: {exc}", True)
        self._mics = [(None, "System default")] + [(name.rsplit(" (", 1)[0], name) for _, name in devices]
        self.mic_combo.configure(values=[lbl for _, lbl in self._mics])
        cur = self.cfg.get("input_device")
        label = next((lbl for v, lbl in self._mics if v == cur), None)
        self.mic_combo.set(label or (str(cur) if cur is not None else "System default"))

    def _on_mic(self) -> None:
        labels = [lbl for _, lbl in self._mics]
        self.cfg["input_device"] = self._mics[labels.index(self.mic_combo.get())][0]

    def _levels_text(self, audio) -> str:
        """Voice vs background level, to help pick the silence level."""
        from ...live import frame_rms

        rms = frame_rms(audio)
        if rms.size == 0:
            return ""
        import numpy as np

        voice, background = float(np.percentile(rms, 90)), float(np.percentile(rms, 10))
        threshold = float(self.cfg.get("silence_threshold", 0.01))
        hint = "good" if background < threshold < voice else (
            "raise the silence level" if background >= threshold else "lower the silence level")
        return (f"Levels: your voice ~{voice:.3f}, background ~{background:.3f}, "
                f"silence level {threshold:.3f} ({hint}).")

    def _test_mic(self) -> None:
        from ...recorder import Recorder

        rec = Recorder(16000, self.cfg.get("input_device"), float(self.cfg.get("silence_threshold", 0.01)))
        try:
            rec.start()
        except Exception as exc:  # noqa: BLE001
            self.mic_out.configure(text=f"Microphone error: {exc}", style="Err.TLabel")
            return
        self.mic_btn.configure(state="disabled")
        self.mic_out.configure(text="Listening... speak now", style="Card.TLabel")
        end = time.time() + 5

        def tick():
            if time.time() < end:
                self.level_bar["value"] = rec.level * 100
                self.win.after(50, tick)
                return
            audio = rec.stop()
            self.level_bar["value"] = 0
            self.mic_out.configure(text="Transcribing...")
            lang = self.cfg.get("language")
            levels = self._levels_text(audio)
            self._bg(lambda: self.engine.transcriber.transcribe(audio, language=lang),
                     lambda text: (self.mic_out.configure(
                         text=f"Heard: {text or '(nothing - check the device)'}\n{levels}"),
                                   self.mic_btn.configure(state="normal")),
                     lambda exc: (self.mic_out.configure(text=f"Error: {exc}", style="Err.TLabel"),
                                  self.mic_btn.configure(state="normal")))

        tick()

