"""macOS integration: permissions, front app, login item, sounds, PATH for GUI launches.

Everything here is a no-op or returns a neutral value when the Cocoa bindings are missing,
so callers don't need their own platform checks beyond `sys.platform == "darwin"`.
"""

from __future__ import annotations

import logging
import os
import plistlib
import signal
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

BUNDLE_ID = "io.github.pablokaer.claude-dictate"
ACCESSIBILITY_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
MICROPHONE_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"
EXTRA_PATH = ("~/.local/bin", "~/.claude/local", "/opt/homebrew/bin", "/usr/local/bin", "~/.npm-global/bin")
_MARK = "__CLAUDE_DICTATE_PATH__"


# ---------------------------------------------------------------- PATH
def merge_paths(*paths: str | None) -> str:
    seen: list[str] = []
    for value in paths:
        for part in (value or "").split(os.pathsep):
            part = os.path.expanduser(part.strip())
            if part and part not in seen:
                seen.append(part)
    return os.pathsep.join(seen)


def login_shell_path(timeout: float = 6.0) -> str | None:
    """PATH as the user's login shell sets it. Apps opened from Finder get only /usr/bin:/bin:...,
    which misses Homebrew, ~/.local/bin (Claude Code) and node."""
    shell = os.environ.get("SHELL") or "/bin/zsh"
    try:
        out = subprocess.run([shell, "-ilc", f'printf "{_MARK}%s{_MARK}" "$PATH"'], capture_output=True,
                             text=True, timeout=timeout, stdin=subprocess.DEVNULL).stdout
    except Exception:  # noqa: BLE001
        log.debug("login shell PATH failed", exc_info=True)
        return None
    parts = out.split(_MARK)
    return parts[1] if len(parts) >= 3 else None


def fix_path() -> None:
    os.environ["PATH"] = merge_paths(os.environ.get("PATH"), login_shell_path(), os.pathsep.join(EXTRA_PATH))


# ---------------------------------------------------------------- permissions
def accessibility_trusted(prompt: bool = False) -> bool | None:
    """True/False, or None if it can't be checked. prompt=True shows the system's
    'Claude Dictate would like to control this computer' dialog when not yet allowed."""
    try:
        from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
    except Exception:  # noqa: BLE001
        try:
            from HIServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
        except Exception:  # noqa: BLE001
            return None
    try:
        return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: bool(prompt)}))
    except Exception:  # noqa: BLE001
        return None


def open_settings_pane(url: str = ACCESSIBILITY_URL) -> None:
    try:
        subprocess.Popen(["open", url])
    except OSError:
        pass


# ---------------------------------------------------------------- apps
def _workspace():
    from AppKit import NSWorkspace

    return NSWorkspace.sharedWorkspace()


def _app_name(app) -> str:
    try:
        url = app.executableURL()
        if url is not None:
            return str(url.lastPathComponent()).lower()
    except Exception:  # noqa: BLE001
        pass
    return str(app.localizedName() or "").lower()


def frontmost_app() -> tuple[str, int | None]:
    """(app name, pid) of the app in front, e.g. ('slack', 1234)."""
    try:
        app = _workspace().frontmostApplication()
        if app is None:
            return "", None
        return _app_name(app), int(app.processIdentifier())
    except Exception:  # noqa: BLE001
        log.debug("frontmost_app failed", exc_info=True)
        return "", None


def running_apps() -> list[str]:
    try:
        from AppKit import NSApplicationActivationPolicyRegular

        apps = _workspace().runningApplications()
        return sorted({_app_name(a) for a in apps if a.activationPolicy() == NSApplicationActivationPolicyRegular} - {""})
    except Exception:  # noqa: BLE001
        return []


def activate_pid(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        from AppKit import NSRunningApplication

        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(int(pid))
        return bool(app and app.activateWithOptions_(1 << 1))  # NSApplicationActivateIgnoringOtherApps
    except Exception:  # noqa: BLE001
        return False


def make_accessory_app() -> None:
    """Menu-bar app: no Dock icon, and starting it doesn't take focus from what you're typing in."""
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyAccessory

        NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    except Exception:  # noqa: BLE001
        log.debug("could not make an accessory app", exc_info=True)


def activate_self() -> None:
    try:
        from AppKit import NSApplication

        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- sounds
SOUNDS = {"start": "Tink", "stop": "Pop", "done": "Glass", "cancel": "Funk", "error": "Basso", "mode": "Morse"}


def play_sound(kind: str) -> None:
    name = SOUNDS.get(kind)
    path = f"/System/Library/Sounds/{name}.aiff"
    if name and os.path.exists(path):
        try:
            subprocess.Popen(["afplay", "-v", "0.4", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


# ---------------------------------------------------------------- login item
def app_bundle() -> Path | None:
    """The .app this process runs from (packaged build), else None."""
    exe = Path(sys.executable).resolve()
    for parent in exe.parents:
        if parent.suffix == ".app":
            return parent
    return None


def launch_agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{BUNDLE_ID}.plist"


def launch_command() -> list[str]:
    bundle = app_bundle() if getattr(sys, "frozen", False) else None
    if bundle is not None:
        return ["/usr/bin/open", "-g", "-a", str(bundle), "--args", "--background"]
    return [sys.executable, "-m", "claude_dictate", "--background"]


def launch_agent_plist(program: list[str], workdir: str | None = None) -> bytes:
    spec = {"Label": BUNDLE_ID, "ProgramArguments": program, "RunAtLoad": True,
            "ProcessType": "Interactive", "LimitLoadToSessionType": "Aqua"}
    if workdir:
        spec["WorkingDirectory"] = workdir
    return plistlib.dumps(spec)


def is_launch_at_login() -> bool:
    return launch_agent_path().exists()


def set_launch_at_login(enabled: bool, workdir: str | None = None) -> None:
    path = launch_agent_path()
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(launch_agent_plist(launch_command(), workdir))
    elif path.exists():
        path.unlink()


# ---------------------------------------------------------------- other copies
def other_instances(ps_output: str, keep: set[int]) -> list[int]:
    pids = []
    for line in ps_output.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2 or not parts[0].isdigit():
            continue
        pid, command = int(parts[0]), parts[1]
        if pid in keep:
            continue
        if "claude_dictate" in command or "Claude Dictate.app/Contents/MacOS" in command:
            pids.append(pid)
    return pids


def kill_other_instances() -> int:
    try:
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=10).stdout
    except Exception:  # noqa: BLE001
        return 0
    pids = other_instances(out, {os.getpid(), os.getppid()})
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    return len(pids)
