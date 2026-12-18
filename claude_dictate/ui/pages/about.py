"""About page."""

from __future__ import annotations

import copy
import logging
import os
import subprocess
import sys
from tkinter import ttk

from ... import __version__
from ... import config as config_mod
from ...claude_formatter import claude_status
from ...hotkeys import pretty
from ...history import speed_summary
from ..widgets import row, section

log = logging.getLogger(__name__)


def _last_text(t: dict) -> str:
    claude = t.get("claude", "off")
    claude_txt = {"warm": f"Claude {t.get('claude_seconds', 0):.1f} s (pre-warmed)",
                  "cold": f"Claude {t.get('claude_seconds', 0):.1f} s (cold start)",
                  "skipped": "Claude skipped (Smart Clean)", "off": "no Claude", "error": "Claude failed"}.get(claude, "")
    return (f"{t.get('total', 0):.1f} s  =  Whisper {t.get('whisper', 0):.1f} s + {claude_txt}"
            f" + paste {t.get('paste', 0):.1f} s")


class AboutPage:
    """Mixin for SettingsWindow."""

    # ================================================================== About
    def _build_about(self):
        page, b = self._scroll_page()
        s = section(b, "Claude Dictate", "Voice dictation for any app, inspired by superwhisper. Whisper turns your "
                    "voice into text on your PC; Claude (through your Claude subscription) polishes it.")
        e = self.engine
        for label, value in (("Version", __version__), ("State", e.state), ("Active mode", e.mode_spec()["label"]),
                             ("Whisper", self.app.model_status),
                             ("Dictation shortcut", pretty(e.cfg["hotkey_toggle"]))):
            r = row(s, label)
            ttk.Label(r, text=value, style="CardBold.TLabel").pack(side="left")

        s = section(b, "Speed", "How long you wait after you stop speaking.")
        last = e.last_timing
        if last:
            r = row(s, "Last dictation")
            ttk.Label(r, text=_last_text(last), style="CardBold.TLabel").pack(side="left")
        if e.history:
            summary = speed_summary(e.history.list(limit=200))
            if summary["median"] is not None:
                r = row(s, "Typical wait (median)", f"Over your last {summary['count']} dictations.")
                ttk.Label(r, text=f"{summary['median']:.1f} s", style="CardBold.TLabel").pack(side="left")
                names = {"warm": "Claude pre-warmed", "cold": "Claude cold start", "skipped": "Smart Clean (no Claude)",
                         "off": "No Claude (Voice)", "error": "Claude failed"}
                for mode, (n, med) in sorted(summary["by_mode"].items()):
                    r = row(s, f"  {names.get(mode, mode)}", f"{n} dictation(s)")
                    ttk.Label(r, text=f"{med:.1f} s", style="Card.TLabel").pack(side="left")
        ttk.Label(s, text="Settings > Models > Speed has the speed test and the options behind these numbers.",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(6, 0))

        s = section(b, "Files")
        data = config_mod.data_dir()
        for label, path in (("Data folder", data), ("Settings file", config_mod.config_path()),
                            ("Log file", data / "claude_dictate.log")):
            r = row(s, label, str(path))
            ttk.Button(r, text="Open", style="Ghost.TButton", command=lambda p=path: self._open(p)).pack(side="left")

        s = section(b, "Claude account")
        out = ttk.Label(s, text="", style="Card.TLabel", wraplength=640, justify="left")
        cfg = copy.deepcopy(self.cfg)
        ttk.Button(s, text="Check Claude login", command=lambda: (
            out.configure(text="Checking..."),
            self._bg(lambda: claude_status(cfg), lambda res: out.configure(text=res)))).pack(anchor="w")
        out.pack(anchor="w", pady=(8, 0))

        s = section(b, "Quick help")
        for line in (
            f"• {pretty(e.cfg['hotkey_toggle'])}: start, then again to paste where your cursor is.",
            f"• {pretty(e.cfg['hotkey_cancel'])} while recording: cancel.   "
            f"{pretty(e.cfg['hotkey_cycle_mode'])}: next mode.",
            "• Voice command mode: select text, press its shortcut, say what to change, press again.",
            "• Run as administrator only if you need to dictate into apps that run as administrator.",
            "• Launching Claude Dictate again while it runs opens this window.",
        ):
            ttk.Label(s, text=line, style="Card.TLabel", wraplength=660, justify="left").pack(anchor="w", pady=2)
        return page

    @staticmethod
    def _open(path) -> None:
        path = str(path)
        if not os.path.exists(path):
            open(path, "a", encoding="utf-8").close()
        if sys.platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", path])

