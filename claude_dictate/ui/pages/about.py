"""Settings > Advanced: speed numbers and files."""

from __future__ import annotations

import logging
import os
from tkinter import ttk

from ... import __version__
from ... import config as config_mod
from ...osinfo import open_path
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
    """Mixin for SettingsWindow: speed numbers and files, in Settings > Advanced."""

    def _sec_diagnostics(self, a) -> None:
        e = self.engine
        s = section(a, "Speed", "How long you wait after you stop speaking.")
        last = e.last_timing
        if last:
            r = row(s, "Last dictation")
            ttk.Label(r, text=_last_text(last), style="CardBold.TLabel").pack(side="left")
        shown = bool(last)
        if e.history:
            summary = speed_summary(e.history.list(limit=200))
            if summary["median"] is not None:
                shown = True
                r = row(s, "Typical wait (median)", f"Over your last {summary['count']} dictations.")
                ttk.Label(r, text=f"{summary['median']:.1f} s", style="CardBold.TLabel").pack(side="left")
                names = {"warm": "Claude pre-warmed", "cold": "Claude cold start", "skipped": "Smart Clean (no Claude)",
                         "off": "No Claude (Voice)", "error": "Claude failed"}
                for mode, (n, med) in sorted(summary["by_mode"].items()):
                    r = row(s, f"  {names.get(mode, mode)}", f"{n} dictation(s)")
                    ttk.Label(r, text=f"{med:.1f} s", style="Card.TLabel").pack(side="left")
        if not shown:
            ttk.Label(s, text="No dictations yet.", style="CardMuted.TLabel").pack(anchor="w")

        s = section(a, "Files", f"Claude Dictate {__version__}.")
        data = config_mod.data_dir()
        for label, path in (("Data folder", data), ("Settings file", config_mod.config_path()),
                            ("Log file", data / "claude_dictate.log")):
            r = row(s, label, str(path))
            ttk.Button(r, text="Open", style="Ghost.TButton", command=lambda p=path: self._open(p)).pack(side="left")

    @staticmethod
    def _open(path) -> None:
        path = str(path)
        if not os.path.exists(path):
            open(path, "a", encoding="utf-8").close()
        open_path(path)

