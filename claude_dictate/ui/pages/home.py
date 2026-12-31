"""Home page: what you need day to day - status, mode, shortcuts and the latest dictations."""

from __future__ import annotations

import copy
import logging
import time
import tkinter as tk
from tkinter import ttk

from ...claude_formatter import claude_status
from ...hotkeys import pretty
from ...paster import copy_to_clipboard
from ..widgets import row, section

log = logging.getLogger(__name__)

RECENT = 5
STATE_TEXT = {"idle": "Ready", "recording": "Recording", "processing": "Working", "loading": "Loading the Whisper model"}


def claude_summary(status: str) -> tuple[str, bool]:
    """One short line from claude_status() output, and whether it looks usable."""
    account = next((line.split(":", 1)[1].strip() for line in status.splitlines() if line.startswith("Account:")), "")
    if not account:
        return (status.splitlines()[0][:80] if status else "Claude Code not found"), False
    bad = any(w in account.lower() for w in ("not logged", "not authenticated", "error", "exit ", "login required"))
    first = account.splitlines()[0][:70]
    return ("Claude Code: " + first if not bad else "Claude Code: not logged in - run 'claude' once"), not bad


class HomePage:
    """Mixin for SettingsWindow."""

    def _build_home(self):
        page, b = self._scroll_page()
        e = self.engine

        s = section(b, "Status")
        r = row(s, "Claude Dictate")
        self.home_state = ttk.Label(r, text=STATE_TEXT.get(e.state, e.state), style="CardBold.TLabel")
        self.home_state.pack(side="left")
        r = row(s, "Whisper (speech to text)")
        self.home_model = ttk.Label(r, text=self.app.model_status, style="CardBold.TLabel")
        self.home_model.pack(side="left")
        r = row(s, "Claude (formatting)")
        self.home_claude = ttk.Label(r, text="Checking...", style="CardMuted.TLabel")
        self.home_claude.pack(side="left")
        self._home_check_claude()

        s = section(b, "Mode", f"What your dictation shortcut does. {pretty(e.cfg.get('hotkey_cycle_mode'))} "
                    "switches to the next one.")
        self.home_mode_var = tk.StringVar(value=e.cfg["mode"])
        grid = ttk.Frame(s, style="Card.TFrame")
        grid.pack(fill="x", pady=(2, 0))
        for i, (key, spec) in enumerate(e.cfg["modes"].items()):
            ttk.Radiobutton(grid, text=spec["label"], value=key, variable=self.home_mode_var,
                            command=lambda k=key: self._home_set_mode(k)).grid(row=i // 3, column=i % 3, sticky="w",
                                                                                padx=(0, 18), pady=2)

        s = section(b, "Shortcuts")
        for label, key in (("Dictate (start / stop and paste)", "hotkey_toggle"),
                           ("Improve selected text", "hotkey_improve_selection"),
                           ("Next mode", "hotkey_cycle_mode"), ("Paste the last dictation again", "hotkey_paste_last")):
            if e.cfg.get(key):
                r = row(s, label)
                ttk.Label(r, text=pretty(e.cfg[key]), style="Key.TLabel").pack(side="left")
        ttk.Button(s, text="Change shortcuts", style="Ghost.TButton",
                   command=lambda: self.show("settings")).pack(anchor="w", pady=(6, 0))

        s = section(b, "Recent dictations")
        self.home_recent = ttk.Frame(s, style="Card.TFrame")
        self.home_recent.pack(fill="x")
        self._home_fill_recent()
        bar = ttk.Frame(s, style="Card.TFrame")
        bar.pack(fill="x", pady=(8, 0))
        ttk.Button(bar, text="See all", style="Ghost.TButton", command=lambda: self.show("history")).pack(side="left")
        ttk.Button(bar, text="Transcribe a file...", style="Ghost.TButton",
                   command=self.open_file_dialog).pack(side="left", padx=8)
        ttk.Button(bar, text="Test microphone", style="Ghost.TButton", command=self.test_microphone).pack(side="left")
        return page

    # ------------------------------------------------------------------ parts
    def _home_fill_recent(self) -> None:
        box = getattr(self, "home_recent", None)
        if box is None or not box.winfo_exists():
            return
        for child in box.winfo_children():
            child.destroy()
        entries = self.engine.history.list(limit=RECENT) if self.engine.history else []
        if not entries:
            ttk.Label(box, text=f"Nothing yet. Press {pretty(self.engine.cfg.get('hotkey_toggle'))} and speak.",
                      style="CardMuted.TLabel").pack(anchor="w")
            return
        labels = {k: m["label"] for k, m in self.engine.cfg["modes"].items()}
        for entry in entries:
            text = (entry.get("final") or entry.get("raw") or "").strip()
            line = ttk.Frame(box, style="Card.TFrame")
            line.pack(fill="x", pady=2)
            ttk.Button(line, text="Copy", style="Ghost.TButton", width=6,
                       command=lambda t=text: (copy_to_clipboard(t), self.set_status("Copied to clipboard"))
                       ).pack(side="right")
            when = time.strftime("%H:%M", time.localtime(entry["ts"]))
            short = text.replace("\n", " ")
            short = short if len(short) <= 72 else short[:69] + "..."
            ttk.Label(line, text=f"{when}  ·  {labels.get(entry.get('mode'), entry.get('mode') or '')}",
                      style="CardMuted.TLabel", width=24).pack(side="left")
            ttk.Label(line, text=short or "(empty)", style="Card.TLabel").pack(side="left", fill="x", expand=True)

    def _home_set_mode(self, key: str) -> None:
        self.engine.set_mode(key)

    def _home_check_claude(self) -> None:
        cached = getattr(self.app, "claude_summary", None)
        if cached is not None:
            self._home_show_claude(cached)
            return
        cfg = copy.deepcopy(self.cfg)

        def done(status: str) -> None:
            self.app.claude_summary = claude_summary(status)
            self._home_show_claude(self.app.claude_summary)

        self._bg(lambda: claude_status(cfg), done,
                 lambda exc: self._home_show_claude((f"Couldn't check Claude: {exc}", False)))

    def _home_show_claude(self, summary: tuple[str, bool]) -> None:
        label = getattr(self, "home_claude", None)
        if label is not None and label.winfo_exists():
            text, ok = summary
            label.configure(text=text, style="CardBold.TLabel" if ok else "Err.TLabel")

    # ------------------------------------------------------------------ called by the window
    def home_on_state(self) -> None:
        label = getattr(self, "home_state", None)
        if label is not None and label.winfo_exists():
            label.configure(text=STATE_TEXT.get(self.engine.state, self.engine.state))

    def home_on_mode(self, mode: str) -> None:
        var = getattr(self, "home_mode_var", None)
        if var is not None:
            var.set(mode)

    def home_on_model_status(self, text: str) -> None:
        label = getattr(self, "home_model", None)
        if label is not None and label.winfo_exists():
            label.configure(text=text)

    def home_on_history(self) -> None:
        self._home_fill_recent()
