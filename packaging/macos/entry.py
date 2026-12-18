"""Entry point of the packaged macOS app (PyInstaller)."""

import sys

from claude_dictate.__main__ import run

if __name__ == "__main__":
    sys.exit(run())
