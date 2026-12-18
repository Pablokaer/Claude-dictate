"""The keyboard backend: the `keyboard` package on Windows, a Quartz event tap on macOS.

Both expose the same small API (add_hotkey, remove_hotkey, is_pressed, read_hotkey, unhook_all,
send, write), so the hotkey manager, paster and context code don't care which one they get.
"""

from __future__ import annotations

import sys

_backend = None


def backend():
    global _backend
    if _backend is None:
        if sys.platform == "darwin":
            from .mac_keys import MacKeyboard

            _backend = MacKeyboard()
        else:
            import keyboard

            _backend = keyboard
    return _backend
