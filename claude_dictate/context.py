"""What the user is working in: foreground app, selected text, clipboard (Windows and macOS)."""

from __future__ import annotations

import logging
import os
import sys
import time
import uuid

log = logging.getLogger(__name__)


def foreground_app() -> tuple[str, str]:
    """Return (exe name, window title) of the focused window, lower-cased exe. ('', '') if unknown.
    On macOS: (app name, '') - window titles would need the Screen Recording permission."""
    if sys.platform == "darwin":
        from .macos import frontmost_app

        return frontmost_app()[0], ""
    if sys.platform != "win32":
        return "", ""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "", ""
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = _exe_for_pid(pid.value, kernel32)
        return exe, title
    except Exception:  # noqa: BLE001
        log.debug("foreground_app failed", exc_info=True)
        return "", ""


def _exe_for_pid(pid: int, kernel32) -> str:
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def running_apps() -> list[str]:
    """Exe names of apps with visible windows (for the auto-activation picker)."""
    if sys.platform == "darwin":
        from .macos import running_apps as mac_apps

        return mac_apps()
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        found: set[str] = set()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                exe = _exe_for_pid(pid.value, kernel32)
                if exe:
                    found.add(exe)
            return True

        user32.EnumWindows(cb, 0)
        return sorted(found)
    except Exception:  # noqa: BLE001
        return []


def read_clipboard() -> str:
    try:
        import pyperclip

        return pyperclip.paste() or ""
    except Exception:  # noqa: BLE001
        return ""


def copy_selection(timeout: float = 0.5) -> str:
    """Copy the current selection with Ctrl+C (Cmd+C) and return it, leaving the clipboard as it was."""
    import pyperclip

    from .keys import backend
    from .osinfo import COPY_KEYS
    from .paster import wait_for_modifiers_release

    keyboard = backend()
    wait_for_modifiers_release(keyboard)
    try:
        previous = pyperclip.paste()
    except Exception:  # noqa: BLE001
        previous = None
    marker = f"__claude_dictate_{uuid.uuid4().hex}__"
    pyperclip.copy(marker)
    keyboard.send(COPY_KEYS)
    selected = ""
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.03)
        try:
            current = pyperclip.paste()
        except Exception:  # noqa: BLE001
            continue
        if current != marker:
            selected = current or ""
            break
    try:
        pyperclip.copy(previous if previous is not None else "")
    except Exception:  # noqa: BLE001
        pass
    return selected


def focus_token():
    """Something that identifies the app being dictated into (macOS: its pid), or None."""
    if sys.platform == "darwin":
        from .macos import frontmost_app

        return frontmost_app()[1]
    return None


def refocus(token) -> None:
    """Before pasting: if our own window took focus meanwhile, give it back to the target app."""
    if sys.platform != "darwin" or not token:
        return
    from .macos import activate_pid, frontmost_app

    _name, pid = frontmost_app()
    if pid == os.getpid() and pid != token and activate_pid(token):
        time.sleep(0.15)
