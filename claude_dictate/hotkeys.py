"""Global hotkeys (the `keyboard` library on Windows, a Quartz event tap on macOS), with
pause/resume for hotkey capture in Settings."""

from __future__ import annotations

import logging
import sys
import threading
from typing import Callable

log = logging.getLogger(__name__)


def normalize(hotkey: str | None) -> str:
    return "+".join(p.strip().lower() for p in (hotkey or "").split("+") if p.strip())


MAC_NAMES = {"alt": "Option", "right alt": "Right Option", "cmd": "Cmd", "windows": "Cmd",
             "right cmd": "Right Cmd", "ctrl": "Control", "right ctrl": "Right Control"}


def pretty(hotkey: str | None) -> str:
    if not hotkey:
        return "(none)"
    names = MAC_NAMES if sys.platform == "darwin" else {}
    return " + ".join(names.get(p) or (p.capitalize() if len(p) > 1 else p.upper()) for p in normalize(hotkey).split("+"))


class HotkeyManager:
    """Registers a set of named bindings and can swap them atomically."""

    def __init__(self, kb=None):
        self._kb = kb
        self._handles: list = []
        self._bindings: dict[str, tuple[str, Callable, bool]] = {}
        self._lock = threading.RLock()
        self.paused = False

    @property
    def kb(self):
        if self._kb is None:
            from .keys import backend

            self._kb = backend()
        return self._kb

    def set_bindings(self, bindings: dict[str, tuple[str, Callable, bool]]) -> dict[str, str]:
        """bindings: name -> (hotkey, callback, suppress). Returns {name: error} for invalid ones."""
        with self._lock:
            self._bindings = {k: v for k, v in bindings.items() if v[0]}
            return self._apply()

    def _apply(self) -> dict[str, str]:
        self._remove_all()
        errors: dict[str, str] = {}
        if self.paused:
            return errors
        used: dict[str, str] = {}
        for name, (hotkey, callback, suppress) in self._bindings.items():
            hk = normalize(hotkey)
            if hk in used:
                errors[name] = f"{pretty(hk)} is already used by {used[hk]}"
                continue
            try:
                self._handles.append(self.kb.add_hotkey(hk, callback, suppress=suppress, trigger_on_release=False))
                used[hk] = name
            except Exception as exc:  # noqa: BLE001
                errors[name] = f"Invalid hotkey '{hotkey}': {exc}"
        for name, err in errors.items():
            log.warning("Hotkey %s: %s", name, err)
        return errors

    def _remove_all(self) -> None:
        for h in self._handles:
            try:
                self.kb.remove_hotkey(h)
            except Exception:  # noqa: BLE001
                pass
        self._handles = []

    def pause(self) -> None:
        with self._lock:
            self.paused = True
            self._remove_all()

    def resume(self) -> None:
        with self._lock:
            self.paused = False
            self._apply()

    def is_pressed(self, hotkey: str) -> bool:
        try:
            return bool(self.kb.is_pressed(normalize(hotkey)))
        except Exception:  # noqa: BLE001
            return False

    def add_temporary(self, hotkey: str, callback: Callable):
        try:
            return self.kb.add_hotkey(normalize(hotkey), callback, suppress=False)
        except Exception:  # noqa: BLE001
            return None

    def remove(self, handle) -> None:
        if handle is None:
            return
        try:
            self.kb.remove_hotkey(handle)
        except Exception:  # noqa: BLE001
            pass

    def capture(self) -> str:
        """Block until the user presses a key combination; return it (e.g. 'ctrl+shift+d')."""
        self.pause()
        try:
            return normalize(self.kb.read_hotkey(suppress=False))
        finally:
            self.resume()

    def shutdown(self) -> None:
        with self._lock:
            self._remove_all()
            try:
                self.kb.unhook_all()
            except Exception:  # noqa: BLE001
                pass
