"""General & Shortcuts pages."""

from __future__ import annotations

import logging
import sys
import tkinter as tk
from tkinter import ttk

from ... import shortcuts
from ..widgets import HotkeyField, row, section
from .common import BEHAVIORS, GLOBAL_HOTKEYS

log = logging.getLogger(__name__)


class GeneralPage:
    """Mixin for SettingsWindow."""

    # ================================================================== General
    def _build_general(self):
        page, b = self._scroll_page()
        s = section(b, "Recording indicator", "A small floating pill shows when Claude Dictate is listening or working. "
                    "Click it to stop, right-click to cancel. It never steals focus.")
        self.check(s, "show_overlay", "Show the recording indicator")
        r = row(s, "Position")
        self.combo(r, [("bottom", "Bottom of the screen"), ("top", "Top of the screen")],
                   self.cfg["overlay_position"], lambda v: self.cfg.__setitem__("overlay_position", v), width=22)

        s = section(b, "Feedback")
        self.check(s, "sounds", "Play sounds when recording starts, stops and finishes")
        self.check(s, "notifications", "Show Windows notifications (mode changes, errors)")
        r = row(s, "Theme", "Applied after saving.")
        self.combo(r, [("dark", "Dark"), ("light", "Light")], self.cfg["theme"],
                   lambda v: self.cfg.__setitem__("theme", v), width=12)

        s = section(b, "Pasting", "How the text gets into the app you're using.")
        r = row(s, "Insert method", "Paste is instant. Type simulates keystrokes for fields that block pasting.")
        self.combo(r, [("paste", "Paste (clipboard + Ctrl+V)"), ("type", "Type it out")],
                   self.cfg["output_method"], lambda v: self.cfg.__setitem__("output_method", v), width=26)
        self.check(s, "restore_clipboard", "Restore my clipboard after pasting")
        self.check(s, "add_trailing_space", "Add a space after each dictation")
        self.check(s, "auto_mode_by_app", "Switch modes automatically by app (set per mode in Modes)")

        s = section(b, "Windows")
        self.vars["startup"] = tk.BooleanVar(value=shortcuts.is_launch_at_startup() if sys.platform == "win32"
                                             else bool(self.cfg.get("launch_at_startup")))
        self.vars["startup"].trace_add("write", lambda *_: self.cfg.__setitem__("launch_at_startup", self.vars["startup"].get()))
        ttk.Checkbutton(s, text="Start Claude Dictate when I sign in to Windows", variable=self.vars["startup"]).pack(anchor="w", pady=3)
        r = row(s, "Shortcuts", "Adds 'Claude Dictate' to the Start menu (search for it with the Windows key).")
        ttk.Button(r, text="Add to Start menu", style="Ghost.TButton",
                   command=lambda: self._make_shortcut(False)).pack(side="left", padx=4)
        ttk.Button(r, text="Add to Desktop", style="Ghost.TButton",
                   command=lambda: self._make_shortcut(True)).pack(side="left")
        return page

    def _make_shortcut(self, desktop: bool) -> None:
        self._bg(lambda: shortcuts.install_shortcuts(desktop=desktop),
                 lambda made: self.set_status("Created: " + ", ".join(str(m) for m in made)))

    # ================================================================== Shortcuts
    def _build_shortcuts(self):
        page, b = self._scroll_page()
        capture = self.engine.hotkeys.capture
        s = section(b, "Global shortcuts", "Click Change, then press the key combination you want. "
                    "Single keys like F9 or Right Ctrl work too. Esc cancels.")
        for key, label, hint, clearable in GLOBAL_HOTKEYS:
            r = row(s, label, hint)
            HotkeyField(r, self.cfg.get(key, ""), capture, (lambda k: lambda v: self.cfg.__setitem__(k, v))(key),
                        allow_clear=clearable).pack(side="right")
        self.check(s, "suppress_hotkey", "Don't pass my shortcuts on to the app in front")
        ttk.Label(s, text="Stops Ctrl+Space from also triggering autocomplete or switching the keyboard layout.",
                  style="CardMuted.TLabel").pack(anchor="w", padx=(24, 0))

        s = section(b, "How the dictation shortcut works")
        var = self._bind("record_behavior", tk.StringVar(value=self.cfg["record_behavior"]))
        for value, label, hint in BEHAVIORS:
            fr = ttk.Frame(s, style="Card.TFrame")
            fr.pack(fill="x", pady=2)
            ttk.Radiobutton(fr, text=label, value=value, variable=var).pack(side="left")
            ttk.Label(fr, text="  " + hint, style="CardMuted.TLabel").pack(side="left")
        r = row(s, "Hybrid: hold longer than (ms) for push-to-talk")
        self.spin(r, "hybrid_hold_ms", 150, 1500, 50)

        s = section(b, "Mode shortcuts", "Each mode can have its own shortcut that starts dictating straight "
                    "into that mode, e.g. Ctrl+Alt+E for Email. It uses the same toggle / push-to-talk behaviour.")
        for mkey, spec in self.cfg["modes"].items():
            r = row(s, spec["label"])
            HotkeyField(r, spec.get("hotkey", ""), capture,
                        (lambda sp: lambda v: sp.__setitem__("hotkey", v))(spec)).pack(side="right")
        if self.engine.hotkey_errors:
            s = section(b, "Problems with the current shortcuts")
            for name, err in self.engine.hotkey_errors.items():
                ttk.Label(s, text=f"{name}: {err}", style="Err.TLabel").pack(anchor="w")
        return page

