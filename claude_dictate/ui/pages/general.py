"""Settings page sections: shortcuts, pasting and sounds."""

from __future__ import annotations

import logging
import sys
import tkinter as tk
from tkinter import ttk

from ... import shortcuts
from ...osinfo import IS_MAC, PRIMARY_LABEL
from ..widgets import HotkeyField, row, section
from .common import BEHAVIORS, GLOBAL_HOTKEYS

log = logging.getLogger(__name__)


class GeneralPage:
    """Mixin for SettingsWindow: the Shortcuts and Pasting parts of the Settings page."""

    # ================================================================== Shortcuts
    def _sec_shortcuts(self, b) -> None:
        capture = self.engine.hotkeys.capture
        s = section(b, "Shortcuts", "Click Change, then press the key combination you want. "
                    + ("Single keys like F9 or Right Option work too. Esc cancels." if IS_MAC
                       else "Single keys like F9 or Right Ctrl work too. Esc cancels."))
        for key, label, hint, clearable in GLOBAL_HOTKEYS:
            r = row(s, label, hint)
            HotkeyField(r, self.cfg.get(key, ""), capture, (lambda k: lambda v: self.cfg.__setitem__(k, v))(key),
                        allow_clear=clearable).pack(side="right")
        choices = [(k, m["label"]) for k, m in self.cfg["modes"].items()
                   if m.get("use_claude") and m.get("kind", "dictation") == "dictation"]
        if choices:
            r = row(s, "Improve selected text with", "Prompt Master reorganises and sharpens a prompt; "
                    "Clean only fixes the writing.")
            current = self.cfg.get("improve_selection_mode") or "prompt"
            self.combo(r, choices, current if current in dict(choices) else choices[0][0],
                       lambda v: self.cfg.__setitem__("improve_selection_mode", v), width=26)
        r = row(s, "Dictation shortcut", "How the start / stop shortcut behaves.")
        self.combo(r, [(v, label) for v, label, _hint in BEHAVIORS], self.cfg["record_behavior"],
                   lambda v: self.cfg.__setitem__("record_behavior", v), width=26)
        ttk.Label(s, text="   ".join(f"{label}: {hint}" for _v, label, hint in BEHAVIORS), style="CardMuted.TLabel",
                  wraplength=700, justify="left").pack(anchor="w", pady=(0, 4))
        self.check(s, "suppress_hotkey", "Don't pass my shortcuts on to the app in front")

        s = section(b, "Mode shortcuts", "Optional: a shortcut that starts dictating straight into one mode, "
                    f"e.g. {'Control+Option+E' if IS_MAC else 'Ctrl+Alt+E'} for Email.")
        for mkey, spec in self.cfg["modes"].items():
            r = row(s, spec["label"])
            HotkeyField(r, spec.get("hotkey", ""), capture,
                        (lambda sp: lambda v: sp.__setitem__("hotkey", v))(spec)).pack(side="right")
        if self.engine.hotkey_errors:
            s = section(b, "Problems with the current shortcuts")
            for name, err in self.engine.hotkey_errors.items():
                ttk.Label(s, text=f"{name}: {err}", style="Err.TLabel").pack(anchor="w")

    def _sec_shortcuts_advanced(self, a) -> None:
        s = section(a, "Shortcut timing")
        r = row(s, "Hybrid: hold longer than (ms) for push-to-talk")
        self.spin(r, "hybrid_hold_ms", 150, 1500, 50)

    # ================================================================== Pasting and sounds
    def _sec_pasting(self, b) -> None:
        s = section(b, "Pasting and sounds", "How the text gets into the app you're using, and how Claude Dictate "
                    "tells you what it's doing.")
        r = row(s, "Insert method", "Paste is instant. Type simulates keystrokes for fields that block pasting.")
        self.combo(r, [("paste", f"Paste (clipboard + {PRIMARY_LABEL}+V)"), ("type", "Type it out")],
                   self.cfg["output_method"], lambda v: self.cfg.__setitem__("output_method", v), width=26)
        self.check(s, "restore_clipboard", "Restore my clipboard after pasting")
        self.check(s, "add_trailing_space", "Add a space after each dictation")
        self.check(s, "auto_mode_by_app", "Switch modes automatically by app (set per mode in Modes)")
        self.check(s, "show_overlay", "Show the recording indicator (click it to stop, right-click to cancel)")
        r = row(s, "Indicator position")
        self.combo(r, [("bottom", "Bottom of the screen"), ("top", "Top of the screen")],
                   self.cfg["overlay_position"], lambda v: self.cfg.__setitem__("overlay_position", v), width=22)
        self.check(s, "sounds", "Play sounds when recording starts, stops and finishes")
        self.check(s, "notifications", "Show notifications (mode changes, errors)")
        r = row(s, "Theme", "Applied after saving.")
        self.combo(r, [("dark", "Dark"), ("light", "Light")], self.cfg["theme"],
                   lambda v: self.cfg.__setitem__("theme", v), width=12)
        self.vars["startup"] = tk.BooleanVar(value=shortcuts.is_launch_at_startup() if sys.platform in ("win32", "darwin")
                                             else bool(self.cfg.get("launch_at_startup")))
        self.vars["startup"].trace_add("write", lambda *_: self.cfg.__setitem__("launch_at_startup", self.vars["startup"].get()))
        login = "Start Claude Dictate when I log in" if IS_MAC else "Start Claude Dictate when I sign in to Windows"
        ttk.Checkbutton(s, text=login, variable=self.vars["startup"]).pack(anchor="w", pady=3)
        if IS_MAC:
            self._mac_permissions(s)

    def _mac_permissions(self, s) -> None:
        from ... import macos

        trusted = macos.accessibility_trusted()
        text = {True: "Allowed", False: "Not allowed yet: shortcuts and pasting won't work",
                None: "Unknown"}[trusted]
        r = row(s, "Accessibility", "Needed for the global shortcut and for pasting into other apps.")
        ttk.Label(r, text=text, style="Ok.TLabel" if trusted else "Err.TLabel").pack(side="left", padx=(0, 8))
        ttk.Button(r, text="Open settings", style="Ghost.TButton",
                   command=lambda: macos.open_settings_pane(macos.ACCESSIBILITY_URL)).pack(side="left")
        r = row(s, "Microphone access", "macOS asks the first time you dictate. Change it here if you said no.")
        ttk.Button(r, text="Open settings", style="Ghost.TButton",
                   command=lambda: macos.open_settings_pane(macos.MICROPHONE_URL)).pack(side="left")
