"""Shared constants for the Settings pages."""

from __future__ import annotations

from typing import Any

from ... import config as config_mod

PAGES = [
    ("home", "Home", "Status, mode and your latest dictations"),
    ("modes", "Modes", "What happens to your words after you speak, like superwhisper modes"),
    ("history", "History", "Everything you dictated, and audio files to transcribe"),
    ("settings", "Settings", "Shortcuts, pasting, microphone, vocabulary and models"),
]

# Page names used before 2.5 (tray, other code, saved links) -> where that content lives now.
TAB_ALIASES = {"general": "home", "about": "home", "shortcuts": "settings", "models": "settings",
               "audio": "settings", "microphone": "settings", "vocabulary": "settings", "file": "history"}

GLOBAL_HOTKEYS = [
    ("hotkey_toggle", "Start / stop dictation", "Press to start; press again to transcribe and paste.", False),
    ("hotkey_cancel", "Cancel recording", "Only active while recording. Discards the audio.", True),
    ("hotkey_cycle_mode", "Switch to next mode", "Cycles through your modes; the tray shows which one is active.", True),
    ("hotkey_paste_last", "Paste last transcript", "Pastes your previous dictation again at the cursor.", True),
    ("hotkey_improve_selection", "Improve selected text",
     "Select text in any app, press this: it's rewritten with the mode below and replaced.", True),
    ("hotkey_settings", "Open this window", "Optional.", True),
]

BEHAVIORS = [
    ("toggle", "Toggle", "Press once to start, press again to stop and paste."),
    ("hold", "Push-to-talk", "Hold the shortcut while you speak; release to paste."),
    ("hybrid", "Hybrid", "Tap to toggle, or hold for push-to-talk (decided by how long you hold)."),
]

KINDS = {"dictation": "Dictation - format what I say", "command": "Voice command - edit the selected text"}


def _lang_choices(with_default: bool) -> list[tuple[Any, str]]:
    out: list[tuple[Any, str]] = []
    if with_default:
        out.append(("__default__", "Use the default language"))
    for code, name in config_mod.LANGUAGES.items():
        out.append((code, name if code is None else f"{name} ({code})"))
    return out


