"""Insert text into whatever window has focus."""

from __future__ import annotations

import logging
import re
import sys
import threading
import time

log = logging.getLogger(__name__)

MODIFIERS = ("ctrl", "shift", "alt", "cmd") if sys.platform == "darwin" else ("ctrl", "shift", "alt", "windows")


def wait_for_modifiers_release(keyboard, timeout: float = 2.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if not any(keyboard.is_pressed(m) for m in MODIFIERS):
                return
        except Exception:  # noqa: BLE001
            return
        time.sleep(0.02)


def apply_replacements(text: str, replacements: list[dict] | None) -> str:
    """Case-insensitive whole-phrase replacements, e.g. 'cloud code' -> 'Claude Code'."""
    for rule in replacements or []:
        src, dst = (rule.get("from") or "").strip(), rule.get("to") or ""
        if not src:
            continue
        pattern = r"(?<!\w)" + re.escape(src) + r"(?!\w)"
        text = re.sub(pattern, lambda _m, d=dst: d, text, flags=re.IGNORECASE)
    return text


def copy_to_clipboard(text: str) -> None:
    import pyperclip

    pyperclip.copy(text)


RESTORE_DELAY = 0.4  # seconds the target app gets to read the clipboard before it is restored


def _restore_later(previous: str, pasted: str, delay: float = RESTORE_DELAY) -> None:
    """Put the user's clipboard back after the paste, without making the app wait for it.
    Skipped if something else has been copied in the meantime."""
    import pyperclip

    def work():
        time.sleep(delay)
        try:
            if pyperclip.paste() == pasted:
                pyperclip.copy(previous)
        except Exception:  # noqa: BLE001
            log.debug("Could not restore clipboard", exc_info=True)

    threading.Thread(target=work, name="clipboard-restore", daemon=True).start()


def insert_text(text: str, method: str = "paste", restore_clipboard: bool = True, press_enter: bool = False) -> None:
    import pyperclip

    from .keys import backend
    from .osinfo import PASTE_KEYS

    if not text:
        return
    keyboard = backend()
    wait_for_modifiers_release(keyboard)

    if method == "type":
        keyboard.write(text, delay=0.002)
    else:
        previous = None
        if restore_clipboard:
            try:
                previous = pyperclip.paste()
            except Exception:  # noqa: BLE001
                previous = None
        pyperclip.copy(text)
        time.sleep(0.03)
        keyboard.send(PASTE_KEYS)
        if restore_clipboard and previous is not None:
            _restore_later(previous, text)
    if press_enter:
        time.sleep(0.05)
        keyboard.send("enter")
