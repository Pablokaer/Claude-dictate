"""Global hotkeys, key state and synthetic typing on macOS, through a Quartz event tap.

`Matcher` holds all the decisions (which hotkey fired, which events to swallow, key state,
hotkey capture) and is plain Python, so it is tested on any OS. `MacKeyboard` feeds it real
keyboard events and posts keystrokes. Needs the Accessibility permission (System Settings ->
Privacy & Security -> Accessibility); until it is granted the tap can't be created, and the
hook keeps retrying in the background so it starts working as soon as it is allowed.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger(__name__)

# macOS virtual key codes (ANSI layout positions)
KEYCODES: dict[str, int] = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12,
    "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
    "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34,
    "p": 35, "enter": 36, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44,
    "n": 45, "m": 46, ".": 47, "tab": 48, "space": 49, "`": 50, "backspace": 51, "esc": 53,
    "f17": 64, "f18": 79, "f19": 80, "f20": 90, "f5": 96, "f6": 97, "f7": 98, "f3": 99, "f8": 100,
    "f9": 101, "f11": 103, "f13": 105, "f16": 106, "f14": 107, "f10": 109, "f12": 111, "f15": 113,
    "home": 115, "page up": 116, "delete": 117, "f4": 118, "end": 119, "f2": 120, "page down": 121,
    "f1": 122, "left": 123, "right": 124, "down": 125, "up": 126,
}
ALIASES = {"return": "enter", "escape": "esc", "spacebar": "space", "pageup": "page up",
           "pagedown": "page down", "del": "delete", "minus": "-", "equals": "=", "comma": ",",
           "period": ".", "slash": "/"}
NAMES = {code: name for name, code in KEYCODES.items()}

# Modifiers: generic name -> flag mask, and the physical keys (key code -> (generic, side, device bit))
MOD_MASK = {"shift": 0x20000, "ctrl": 0x40000, "alt": 0x80000, "cmd": 0x100000}
MOD_KEYS = {
    56: ("shift", "left", 0x2), 60: ("shift", "right", 0x4),
    59: ("ctrl", "left", 0x1), 62: ("ctrl", "right", 0x2000),
    58: ("alt", "left", 0x20), 61: ("alt", "right", 0x40),
    55: ("cmd", "left", 0x8), 54: ("cmd", "right", 0x10),
}
MOD_ALIASES = {"control": "ctrl", "option": "alt", "opt": "alt", "command": "cmd", "windows": "cmd",
               "win": "cmd", "super": "cmd", "meta": "cmd", "left windows": "cmd", "right windows": "right cmd"}
MOD_ORDER = ("ctrl", "alt", "shift", "cmd")


def _mods_in(flags: int) -> frozenset[str]:
    return frozenset(m for m, mask in MOD_MASK.items() if flags & mask)


@dataclass(frozen=True)
class Combo:
    mods: frozenset[str]        # generic modifiers that must be held
    key: int | None = None      # main (non-modifier) key code, if any
    solo: int | None = None     # a single sided modifier used on its own, e.g. right Option


def parse(hotkey: str) -> Combo:
    """'alt+space', 'ctrl+shift+d', 'f9', 'right alt' -> Combo. Raises ValueError if unknown."""
    parts = [p.strip().lower() for p in (hotkey or "").split("+") if p.strip()]
    if not parts:
        raise ValueError("empty hotkey")
    mods: set[str] = set()
    key = solo = None
    for raw in parts:
        name = MOD_ALIASES.get(raw, raw)
        side, _, base = name.partition(" ") if name.startswith(("left ", "right ")) else ("", "", name)
        base = MOD_ALIASES.get(base, base)
        if base in MOD_MASK:
            mods.add(base)
            if side == "right" or (side == "left" and len(parts) == 1):
                solo = next(c for c, (g, s, _) in MOD_KEYS.items() if g == base and s == side)
            continue
        name = ALIASES.get(name, name)
        if name not in KEYCODES:
            raise ValueError(f"unknown key '{raw}'")
        if key is not None:
            raise ValueError("only one non-modifier key per shortcut")
        key = KEYCODES[name]
    if key is not None:
        solo = None
    elif solo is None and len(mods) == 1 and len(parts) == 1:  # e.g. just "alt": the left key
        base = next(iter(mods))
        solo = next(c for c, (g, s, _) in MOD_KEYS.items() if g == base and s == "left")
    return Combo(frozenset(mods), key, solo)


def combo_name(mods, key: int | None = None, solo: int | None = None) -> str:
    if solo is not None and key is None:
        generic, side, _ = MOD_KEYS[solo]
        return generic if side == "left" else f"right {generic}"
    names = [m for m in MOD_ORDER if m in mods]
    if key is not None:
        names.append(NAMES.get(key, f"key{key}"))
    return "+".join(names)


@dataclass
class _Hotkey:
    combo: Combo
    callback: Callable[[], None]
    suppress: bool


class Matcher:
    """Decides what each keyboard event does. on_event() returns False to swallow the event."""

    def __init__(self, dispatch: Callable[[Callable[[], None]], None] | None = None):
        self.dispatch = dispatch or (lambda cb: threading.Thread(target=cb, daemon=True).start())
        self.hotkeys: dict[int, _Hotkey] = {}
        self.down: set[int] = set()
        self.flags = 0
        self.blocked: set[int] = set()
        self._next = 1
        self._lock = threading.Lock()
        self._capture: dict | None = None

    # -- registration
    def add(self, hotkey: str, callback: Callable[[], None], suppress: bool = False) -> int:
        combo = parse(hotkey)
        with self._lock:
            handle = self._next
            self._next += 1
            # a lone modifier can't be swallowed without breaking every shortcut that uses it
            self.hotkeys[handle] = _Hotkey(combo, callback, suppress and combo.key is not None)
        return handle

    def remove(self, handle) -> None:
        with self._lock:
            self.hotkeys.pop(handle, None)

    def clear(self) -> None:
        with self._lock:
            self.hotkeys.clear()

    # -- state
    def is_pressed(self, hotkey: str) -> bool:
        name = (hotkey or "").strip().lower()
        name = MOD_ALIASES.get(name, name)
        if name in MOD_MASK:  # either side
            return bool(self.flags & MOD_MASK[name])
        try:
            combo = parse(hotkey)
        except ValueError:
            return False
        if combo.solo is not None:
            return combo.solo in self.down
        held = _mods_in(self.flags)
        return combo.mods <= held and (combo.key is None or combo.key in self.down)

    # -- capture (Settings -> Change)
    def capture(self, timeout: float = 20.0) -> str:
        cap = {"event": threading.Event(), "result": "", "solo": None, "other": False}
        self._capture = cap
        cap["event"].wait(timeout)
        self._capture = None
        return cap["result"]

    # -- events
    def on_event(self, kind: str, keycode: int, flags: int, repeat: bool = False) -> bool:
        """kind: 'down', 'up' or 'flags' (a modifier changed). Returns True to let the event through."""
        if kind == "flags":
            return self._on_flags(keycode, flags)
        self.flags = flags
        mods = _mods_in(flags)
        if kind == "up":
            self.down.discard(keycode)
            if keycode in self.blocked:
                self.blocked.discard(keycode)
                return False
            return True
        # key down
        self.down.add(keycode)
        cap = self._capture
        if cap is not None and not cap["event"].is_set():
            cap["other"] = True
            cap["result"] = combo_name(mods, keycode)
            cap["event"].set()
            self.blocked.add(keycode)
            return False
        let_through = True
        with self._lock:
            hits = [h for h in self.hotkeys.values() if h.combo.key == keycode and h.combo.mods == mods]
        for h in hits:
            if not repeat:
                self.dispatch(h.callback)
            if h.suppress:
                let_through = False
        if not let_through:
            self.blocked.add(keycode)
        return let_through

    def _on_flags(self, keycode: int, flags: int) -> bool:
        self.flags = flags
        info = MOD_KEYS.get(keycode)
        if info is None:  # caps lock, fn ...
            return True
        generic, _side, device_bit = info
        if flags & device_bit:
            is_down = True
        elif not flags & MOD_MASK[generic]:
            is_down = False
        else:  # no device bits (synthetic event): toggle
            is_down = keycode not in self.down
        cap = self._capture
        if is_down:
            self.down.add(keycode)
            if cap is not None:
                others = _mods_in(flags) - {generic}
                cap["solo"] = keycode if not others and not cap["other"] else None
                cap["other"] = cap["other"] or bool(others)
            mods = _mods_in(flags)
            alone = not (mods - {generic})
            with self._lock:
                hits = [h for h in self.hotkeys.values() if h.combo.key is None and (
                    (h.combo.solo == keycode and alone) if h.combo.solo is not None else h.combo.mods == mods)]
            for h in hits:
                self.dispatch(h.callback)
        else:
            self.down.discard(keycode)
            if cap is not None and not cap["event"].is_set() and cap["solo"] == keycode:
                cap["result"] = combo_name(set(), None, keycode)
                cap["event"].set()
        return True


class MacKeyboard:
    """Same surface as the `keyboard` package, backed by a Quartz event tap."""

    RETRY_SECONDS = 2.0

    def __init__(self):
        self.matcher = Matcher()
        self.active = False           # the tap is running
        self.on_permission_missing: Callable[[], None] | None = None
        self._thread: threading.Thread | None = None
        self._tap = None
        self._loop = None
        self._pid = os.getpid()

    # ---------------------------------------------------------------- tap
    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="mac-keyboard", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        import Quartz as Q

        mask = (1 << Q.kCGEventKeyDown) | (1 << Q.kCGEventKeyUp) | (1 << Q.kCGEventFlagsChanged)
        warned = False
        while True:
            tap = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap,
                                     Q.kCGEventTapOptionDefault, mask, self._callback, None)
            if tap is not None:
                break
            if not warned:
                warned = True
                log.warning("Keyboard hook not allowed yet: grant Accessibility to Claude Dictate")
                if self.on_permission_missing:
                    try:
                        self.on_permission_missing()
                    except Exception:  # noqa: BLE001
                        log.debug("permission callback failed", exc_info=True)
            time.sleep(self.RETRY_SECONDS)
        self._tap = tap
        source = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
        self._loop = Q.CFRunLoopGetCurrent()
        Q.CFRunLoopAddSource(self._loop, source, Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(tap, True)
        self.active = True
        log.info("Keyboard hook active")
        Q.CFRunLoopRun()
        self.active = False

    def _callback(self, proxy, event_type, event, refcon):
        try:
            import Quartz as Q

            if event_type in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
                if self._tap is not None:
                    Q.CGEventTapEnable(self._tap, True)
                return event
            kind = {Q.kCGEventKeyDown: "down", Q.kCGEventKeyUp: "up", Q.kCGEventFlagsChanged: "flags"}.get(event_type)
            if kind is None:
                return event
            if Q.CGEventGetIntegerValueField(event, Q.kCGEventSourceUnixProcessID) == self._pid:
                return event  # our own paste / typing
            keycode = int(Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode))
            flags = int(Q.CGEventGetFlags(event))
            repeat = bool(Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventAutorepeat))
            return event if self.matcher.on_event(kind, keycode, flags, repeat) else None
        except Exception:  # noqa: BLE001
            log.debug("key event failed", exc_info=True)
            return event

    # ---------------------------------------------------------------- keyboard-package API
    def add_hotkey(self, hotkey: str, callback, suppress: bool = False, trigger_on_release: bool = False):
        handle = self.matcher.add(hotkey, callback, suppress)
        self.start()
        return handle

    def remove_hotkey(self, handle) -> None:
        self.matcher.remove(handle)

    def unhook_all(self) -> None:
        self.matcher.clear()

    def is_pressed(self, hotkey: str) -> bool:
        return self.matcher.is_pressed(hotkey)

    def read_hotkey(self, suppress: bool = False) -> str:
        self.start()
        return self.matcher.capture()

    def send(self, hotkey: str) -> None:
        import Quartz as Q

        combo = parse(hotkey)
        if combo.key is None:
            return
        flags = 0
        for m in combo.mods:
            flags |= MOD_MASK[m]
        for down in (True, False):
            event = Q.CGEventCreateKeyboardEvent(None, combo.key, down)
            Q.CGEventSetFlags(event, flags)
            Q.CGEventPost(Q.kCGHIDEventTap, event)
            time.sleep(0.004)

    def write(self, text: str, delay: float = 0.0) -> None:
        """Type text as Unicode (independent of the keyboard layout)."""
        import Quartz as Q

        chunk = 16
        for i in range(0, len(text), chunk):
            part = text[i:i + chunk]
            units = len(part.encode("utf-16-le")) // 2
            for down in (True, False):
                event = Q.CGEventCreateKeyboardEvent(None, 0, down)
                Q.CGEventSetFlags(event, 0)
                Q.CGEventKeyboardSetUnicodeString(event, units, part)
                Q.CGEventPost(Q.kCGHIDEventTap, event)
            time.sleep(max(delay, 0.003))
