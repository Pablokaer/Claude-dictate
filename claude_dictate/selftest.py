"""`--self-test`: check that a build or install has everything it needs, without the GUI.

Used by the release workflow on the packaged Mac app and the installed Windows app, and handy
for "it doesn't start" reports. Prints one line per check; exit code 0 means all required checks
passed. With a WAV file it also loads a Whisper model and transcribes it.
"""

from __future__ import annotations

import copy
import platform
import sys
import time
import traceback
from typing import Callable


def run_self_test(wav: str | None = None, model: str = "tiny", gui: bool = True,
                  out: Callable[[str], None] = print) -> int:
    from . import __version__
    from . import config as config_mod

    failures: list[str] = []

    def check(name: str, func: Callable[[], object], required: bool = True) -> object:
        t0 = time.time()
        try:
            value = func()
        except BaseException as exc:  # noqa: BLE001
            mark = "FAIL" if required else "warn"
            out(f"[{mark}] {name}: {type(exc).__name__}: {exc}")
            if required:
                failures.append(name)
                out(traceback.format_exc().rstrip())
            return None
        detail = f" - {value}" if value not in (None, "", True) else ""
        out(f"[ ok ] {name}{detail} ({time.time() - t0:.1f}s)")
        return value

    out(f"Claude Dictate {__version__} self-test on {platform.platform()} ({platform.machine()}), "
        f"Python {platform.python_version()}{' (packaged)' if getattr(sys, 'frozen', False) else ''}")
    check("data folder", lambda: str(config_mod.data_dir()))
    check("numpy", lambda: __import__("numpy").__version__)
    check("faster-whisper", lambda: __import__("faster_whisper").__version__)
    check("ctranslate2", lambda: __import__("ctranslate2").__version__)
    check("onnxruntime (voice detection)", lambda: __import__("onnxruntime").__version__)
    check("PyAV (audio files)", lambda: __import__("av").__version__)
    check("sounddevice", lambda: __import__("sounddevice").__version__)
    check("microphones", lambda: f"{sum(1 for d in __import__('sounddevice').query_devices() if d['max_input_channels'] > 0)} found",
          required=False)
    check("pyperclip", lambda: __import__("pyperclip").__version__)
    check("Pillow", lambda: __import__("PIL").__version__)
    check("pystray", lambda: __import__("pystray").Icon.__module__)
    check("keyboard backend", _keyboard_backend)
    if sys.platform == "darwin":
        from . import macos

        check("Cocoa (front app)", lambda: macos.frontmost_app()[0] or "none")
        check("Accessibility allowed", lambda: "yes" if macos.accessibility_trusted() else "not yet", required=False)
    check("icons", _icons)
    if gui:
        check("Tk window", _tk)
    check("Claude Code CLI", _claude, required=False)
    if wav:
        def transcribe():
            from .transcriber import Transcriber

            cfg = copy.deepcopy(config_mod.DEFAULTS)
            cfg.update(whisper_model=model, whisper_device="cpu", language="en")
            return repr(Transcriber(cfg).transcribe(wav).strip())

        text = check(f"transcribe {wav} with Whisper {model}", transcribe)
        if text is not None and len(str(text)) <= 2:
            out("[FAIL] transcript is empty")
            failures.append("transcript")
    out("RESULT: " + ("OK" if not failures else "FAILED: " + ", ".join(failures)))
    return 0 if not failures else 1


def _keyboard_backend() -> str:
    if sys.platform == "darwin":
        import Quartz

        from .mac_keys import parse

        parse(config_mod_defaults()["hotkey_toggle"])
        return f"Quartz event tap ({'tap API found' if hasattr(Quartz, 'CGEventTapCreate') else 'tap API missing'})"
    if sys.platform == "win32":
        import keyboard

        return f"keyboard {getattr(keyboard, 'version', '')}".strip()
    return "not used on this OS"


def _claude() -> str:
    from .claude_formatter import find_claude

    return find_claude()


def config_mod_defaults() -> dict:
    from .config import DEFAULTS

    return DEFAULTS


def _icons() -> str:
    from .shortcuts import make_icon_image

    sizes = [make_icon_image(s, 32).size for s in ("idle", "recording", "processing", "loading")]
    return f"{len(sizes)} tray icons"


def _tk() -> str:
    import tkinter as tk

    root = tk.Tk()
    try:
        root.withdraw()
        root.update_idletasks()
        return f"Tk {root.tk.call('info', 'patchlevel')}"
    finally:
        root.destroy()
