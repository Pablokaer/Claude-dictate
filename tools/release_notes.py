"""Print the GitHub Release text for a version: download guide + that version's CHANGELOG entry.

    python tools/release_notes.py 2.3.0 > notes.md
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DOWNLOADS = """\
## Download

| Your computer | File |
|---|---|
| Windows 10 / 11 | `Claude-Dictate-Setup-{v}-Windows.exe` |
| Mac with Apple silicon (M1 or later), macOS 14+ | `Claude-Dictate-{v}-macOS-Apple-Silicon.dmg` |
| Mac with an Intel processor, macOS 13+ | `Claude-Dictate-{v}-macOS-Intel.dmg` |

You also need [Claude Code](https://claude.com/claude-code), logged in once with your Claude Pro/Max account \
(without it, dictation still works and pastes the plain transcript).

**Windows:** run the Setup file. If SmartScreen says "Windows protected your PC", click *More info* > *Run anyway* \
(the installer isn't code-signed).

**Mac (beta):** open the DMG and drag *Claude Dictate* to *Applications*. The app isn't notarized by Apple, so the \
first time macOS blocks it: open *System Settings > Privacy & Security*, scroll down and click *Open Anyway* \
(or run `xattr -dr com.apple.quarantine "/Applications/Claude Dictate.app"` in Terminal). Then allow it under \
*Accessibility* (for the shortcut and pasting) and *Microphone*. It lives in the menu bar; the default shortcut \
is **Option + Space**. After installing a new version, turn its Accessibility switch off and on again.
"""


def changelog_entry(version: str, text: str) -> str:
    match = re.search(rf"^## {re.escape(version)}\b.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not match:
        raise SystemExit(f"CHANGELOG.md has no entry for {version}")
    title = match.group(0).splitlines()[0].removeprefix("## ").strip()
    return f"## What's new in {title}\n{match.group(1).rstrip()}\n"


def main() -> None:
    version = sys.argv[1].lstrip("v")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    print(DOWNLOADS.format(v=version))
    print(changelog_entry(version, changelog))


if __name__ == "__main__":
    main()
