"""Small platform facts shared by the engine and the UI (Windows and macOS)."""

from __future__ import annotations

import os
import subprocess
import sys

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

# The key that goes with C / V for copy and paste.
PRIMARY = "cmd" if IS_MAC else "ctrl"
PRIMARY_LABEL = "Cmd" if IS_MAC else "Ctrl"
PASTE_KEYS = f"{PRIMARY}+v"
COPY_KEYS = f"{PRIMARY}+c"


def mono_font() -> str:
    if IS_WIN:
        return "Consolas"
    return "Menlo" if IS_MAC else "DejaVu Sans Mono"


def open_path(path: str) -> None:
    """Open a file or folder with the system's default app."""
    if IS_WIN:
        os.startfile(path)  # type: ignore[attr-defined]
    elif IS_MAC:
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def app_examples() -> str:
    """Example app names for the per-mode auto-activation list."""
    return "e.g. mail, slack" if IS_MAC else "e.g. outlook.exe"
