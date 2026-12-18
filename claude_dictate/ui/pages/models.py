"""Models page: Whisper and Claude."""

from __future__ import annotations

import copy
import json
import logging
import subprocess
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ... import config as config_mod
from ...osinfo import IS_MAC, mono_font
from ...claude_formatter import claude_status, format_with_claude
from ..theme import font_size
from ..widgets import row, section
from .common import _lang_choices

log = logging.getLogger(__name__)


class ModelsPage:
    """Mixin for SettingsWindow."""

    # ================================================================== Models
    def _build_models(self):
        page, b = self._scroll_page()
        s = section(b, "Speech recognition (Whisper, runs on your PC)",
                    "Your audio never leaves your computer for transcription. Bigger models are more accurate but slower.")
        r = row(s, "Model")
        desc = ttk.Label(s, text=config_mod.WHISPER_MODELS.get(self.cfg["whisper_model"], ""), style="CardMuted.TLabel")

        def set_model(v):
            self.cfg["whisper_model"] = v
            desc.configure(text=config_mod.WHISPER_MODELS.get(v, ""))

        self.combo(r, [(k, k) for k in config_mod.WHISPER_MODELS], self.cfg["whisper_model"], set_model, width=22)
        desc.pack(anchor="e")
        r = row(s, "Default language", "Setting your language is faster and more accurate than auto-detect.")
        self.combo(r, _lang_choices(False), self.cfg.get("language"), lambda v: self.cfg.__setitem__("language", v), width=26)
        if IS_MAC:  # CTranslate2 has no Metal backend: Whisper runs on the CPU (fast on Apple silicon)
            r = row(s, "Processor", "Whisper runs on the CPU on a Mac. Small is a good balance; Base is faster.")
            ttk.Label(r, text="CPU", style="CardBold.TLabel").pack(side="left")
        else:
            r = row(s, "Processor", "Auto uses your NVIDIA GPU when its libraries are installed, otherwise the CPU.")
            self.combo(r, [("auto", "Auto"), ("cuda", "NVIDIA GPU (CUDA)"), ("cpu", "CPU")], self.cfg["whisper_device"],
                       lambda v: self.cfg.__setitem__("whisper_device", v), width=22)
        r = row(s, "Precision")
        self.combo(r, [(v, v) for v in ("auto", "int8", "int8_float16", "float16", "float32")],
                   self.cfg["whisper_compute_type"], lambda v: self.cfg.__setitem__("whisper_compute_type", v), width=14)
        r = row(s, "Beam size", "Higher = slightly more accurate, slower.")
        self.spin(r, "beam_size", 1, 10)
        self.check(s, "vad_filter", "Skip silence (voice activity detection)")
        self.check(s, "stream_transcription", "Transcribe while I'm speaking (only the last sentence is left when I stop)")
        r = row(s, "Batched mode for audio longer than (seconds)",
                "Much faster on long recordings and files. 0 = never.")
        self.spin(r, "long_audio_batched_seconds", 0, 3600, 10)
        r = row(s, "Status")
        self.model_status = ttk.Label(r, text=self.app.model_status, style="CardBold.TLabel")
        self.model_status.pack(side="left")
        bar = ttk.Frame(s, style="Card.TFrame")
        bar.pack(fill="x", pady=(8, 0))
        ttk.Button(bar, text="Save and load model", command=self.save).pack(side="left")
        if not IS_MAC:
            ttk.Button(bar, text="Install GPU libraries", style="Ghost.TButton", command=self._install_gpu).pack(side="left", padx=8)

        s = section(b, "Claude (uses your Claude Pro/Max subscription)",
                    "Claude Dictate runs the official Claude Code CLI with your claude.ai login, so formatting counts "
                    "against your plan's limits. No API key needed.")
        r = row(s, "Claude Code CLI", "Leave empty to find it automatically.")
        pvar = self._bind("claude_path", tk.StringVar(value=self.cfg.get("claude_path") or ""), lambda v: v.strip() or None)
        ttk.Entry(r, textvariable=pvar, width=34).pack(side="left", padx=(0, 6))
        ttk.Button(r, text="Browse", style="Ghost.TButton", command=lambda: self._browse_claude(pvar)).pack(side="left")
        r = row(s, "Default model", "Used by every mode unless the mode picks its own.")
        mvar = self._bind("claude_model", tk.StringVar(value=self.cfg["claude_model"]))
        ttk.Combobox(r, textvariable=mvar, values=config_mod.CLAUDE_MODELS, width=16).pack(side="left")
        r = row(s, "Timeout (seconds)")
        self.spin(r, "claude_timeout_seconds", 10, 300, 5)
        self.check(s, "use_subscription_only", "Always use my subscription (ignore ANTHROPIC_API_KEY)")
        self.check(s, "fallback_to_raw_on_error", "If Claude fails or my limit is reached, paste the raw transcript")

        s2 = section(b, "Speed", "How Claude Dictate keeps the wait after you stop speaking short.")
        self.check(s2, "claude_prewarm", "Start Claude while I'm speaking, so it's ready the moment I stop")
        self.check(s2, "claude_safe_mode", "Safe mode: don't load my Claude Code CLAUDE.md, skills, plugins, hooks "
                   "or MCP servers for dictation")
        r = row(s2, "Smart Clean: longest text it handles without Claude (characters)",
                "Turn Smart Clean on or off per mode, in Modes.")
        self.spin(r, "smart_skip_max_chars", 0, 5000, 50)
        bar2 = ttk.Frame(s2, style="Card.TFrame")
        bar2.pack(fill="x", pady=(8, 0))
        ttk.Button(bar2, text="Run speed test", command=self._speed_test).pack(side="left")
        ttk.Label(bar2, text="  Compares the old and new Claude call on this PC (9 short requests, about 1 minute).",
                  style="CardMuted.TLabel").pack(side="left")
        self.speed_out = ttk.Label(s2, text="", style="Card.TLabel", justify="left",
                                   font=(mono_font(), font_size(9)))
        self.speed_out.pack(anchor="w", fill="x", pady=(8, 0))

        s = section(b, "Advanced")
        r = row(s, "Extra CLI arguments (JSON list)", "Advanced. The defaults keep each call fast and tool-free.")
        avar = tk.StringVar(value=json.dumps(self.cfg.get("claude_extra_args") or []))
        self.vars["extra_args"] = avar
        ttk.Entry(r, textvariable=avar, width=44).pack(side="left")
        bar = ttk.Frame(s, style="Card.TFrame")
        bar.pack(fill="x", pady=(8, 0))
        self.claude_out = ttk.Label(s, text="", style="Card.TLabel", wraplength=640, justify="left")
        ttk.Button(bar, text="Check Claude login", command=self._check_claude).pack(side="left")
        ttk.Button(bar, text="Test formatting", style="Ghost.TButton", command=self._test_claude).pack(side="left", padx=8)
        self.claude_out.pack(anchor="w", fill="x", pady=(8, 0))
        return page

    def _speed_test(self) -> None:
        from ... import benchmark

        cfg = copy.deepcopy(self.cfg)
        lines: list[str] = []
        root = self.app.root

        def out(line: str) -> None:
            lines.append(line)
            root.after(0, lambda: self.speed_out.configure(text="\n".join(lines[-12:])))

        out("Running... keep using your PC normally.")
        self._bg(lambda: benchmark.benchmark_claude(cfg, out=out), lambda _res: None,
                 lambda exc: out(f"Speed test failed: {exc}"))

    def _browse_claude(self, var: tk.StringVar) -> None:
        path = filedialog.askopenfilename(parent=self.win, title="Find claude" if IS_MAC else "Find claude.exe",
                                          filetypes=[("Claude CLI", "claude.exe claude.cmd claude"), ("All files", "*.*")])
        if path:
            var.set(path)

    def _check_claude(self) -> None:
        self.claude_out.configure(text="Checking...", style="Card.TLabel")
        cfg = copy.deepcopy(self.cfg)
        self._bg(lambda: claude_status(cfg), lambda res: self.claude_out.configure(text=res))

    def _test_claude(self) -> None:
        self.claude_out.configure(text="Asking Claude...", style="Card.TLabel")
        cfg = copy.deepcopy(self.cfg)
        try:
            cfg["claude_extra_args"] = json.loads(self.vars["extra_args"].get() or "[]")
        except ValueError:
            pass
        sample = "um so I wanted to uh check if the meeting tomorrow is still on at three"
        t0 = time.time()
        self._bg(
            lambda: format_with_claude(sample, config_mod.DEFAULT_MODES["clean"]["prompt"], cfg),
            lambda res: self.claude_out.configure(text=f"OK in {time.time() - t0:.1f}s:\n{sample}\n→ {res}", style="Ok.TLabel"),
            lambda exc: self.claude_out.configure(text=f"Failed: {exc}", style="Err.TLabel"),
        )

    def _install_gpu(self) -> None:
        if not messagebox.askyesno("Install GPU libraries",
                                   "Download and install NVIDIA cuBLAS and cuDNN (about 1 GB) into Claude Dictate's "
                                   "Python environment?\n\nOnly useful with an NVIDIA graphics card.", parent=self.win):
            return
        self.model_status.configure(text="Installing GPU libraries... (several minutes)")
        cmd = [sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install",
               "nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.*"]

        def work():
            kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform == "win32" else {}
            proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
            if proc.returncode != 0:
                raise RuntimeError((proc.stderr or proc.stdout)[-400:])
            return "GPU libraries installed. Restart Claude Dictate to use the GPU."

        self._bg(work, lambda msg: self.model_status.configure(text=msg),
                 lambda exc: self.model_status.configure(text=f"Install failed: {exc}"))

    def on_model_status(self, text: str) -> None:
        if hasattr(self, "model_status") and self.model_status.winfo_exists():
            self.model_status.configure(text=text)

