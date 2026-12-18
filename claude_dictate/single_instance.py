"""Keep one running copy. Launching again (e.g. from the icon) opens Settings in the running app;
if the running copy is frozen, it is ended and a fresh one starts."""

from __future__ import annotations

import base64
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

PORT = 47653
TOKEN = b"claude-dictate:show:v2\n"
QUIT = b"claude-dictate:quit\n"


# A listening copy accepts a localhost connection at once (the OS completes the handshake even
# if the app is frozen). With nothing listening, Windows retries the connection for about 2 s
# instead of refusing it, so a connect timeout means "nothing running", never "hung".
CONNECT_TIMEOUT = 0.5
REPLY_TIMEOUT = 6.0


def notify_running_instance(command: bytes = TOKEN) -> str | None:
    """None = nothing running. 'ok' = a healthy copy handled it. 'hung' / 'stale' = a copy is
    running but not responding (or is an older version that can't answer)."""
    try:
        conn = socket.create_connection(("127.0.0.1", PORT), timeout=CONNECT_TIMEOUT)
    except OSError:  # refused, or timed out: nothing is listening
        return None
    with conn:
        try:
            conn.settimeout(REPLY_TIMEOUT)
            conn.sendall(command)
            reply = conn.recv(16)
        except socket.timeout:
            return "hung"
        except OSError:
            return None
    if reply == b"ok":
        return "ok"
    return "hung" if reply.startswith(b"hung") else "stale"


def instance_running() -> bool:
    """True if something is listening on our port (connects without sending a command)."""
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=CONNECT_TIMEOUT):
            return True
    except OSError:
        return False


def write_running_info(path: Path, version: str) -> None:
    try:
        path.write_text(json.dumps({"pid": os.getpid(), "version": version}), encoding="utf-8")
    except OSError:
        pass


def read_running_info(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def clear_running_info(path: Path) -> None:
    info = read_running_info(path)
    if info and info.get("pid") == os.getpid():
        try:
            path.unlink()
        except OSError:
            pass


def replace_older_instance(version: str, info_path: Path, wait: float = 8.0) -> str:
    """After an update the old copy keeps running the old code from memory. If the running copy
    is an older version (older copies don't write running.json at all), ask it to quit so this
    launch can start the new one. Returns: none | same | replaced | killed."""
    info = read_running_info(info_path)
    if info and info.get("version") == version:
        return "same"
    if not instance_running():
        return "none"
    log.info("A running copy is version %s; replacing it with %s",
             (info or {}).get("version", "older than 2.2"), version)
    reply = notify_running_instance(QUIT)
    if reply == "ok":
        deadline = time.time() + wait
        while time.time() < deadline:
            if not instance_running():
                time.sleep(0.5)  # let it finish exiting (tray icon, keyboard hooks)
                return "replaced"
            time.sleep(0.2)
    kill_other_instances()
    time.sleep(1.0)
    return "killed"


def kill_other_instances() -> int:
    """End every other Claude Dictate process (frozen or old version). Returns how many were found."""
    if sys.platform == "darwin":
        from .macos import kill_other_instances as mac_kill

        return mac_kill()
    if sys.platform != "win32":
        return 0
    keep = {os.getpid(), os.getppid()}
    script = (
        "$keep = @(" + ",".join(str(p) for p in keep) + ");"
        "$n = 0;"
        "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and "
        "$_.CommandLine -like '*claude_dictate*' -and $keep -notcontains $_.ProcessId } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $n++ };"
        "Write-Output $n"
    )
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        count = int((proc.stdout or "0").strip().splitlines()[-1] or 0)
    except Exception:  # noqa: BLE001
        log.exception("Could not end other instances")
        return 0
    log.warning("Ended %d unresponsive Claude Dictate process(es)", count)
    return count


class InstanceServer:
    def __init__(self, on_show: Callable[[], None], on_quit: Callable[[], None] | None = None,
                 is_alive: Callable[[], bool] | None = None):
        self.on_show = on_show
        self.on_quit = on_quit
        self.is_alive = is_alive or (lambda: True)
        self.closed = False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", PORT))
        self.sock.listen(4)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            if self.closed:
                conn.close()
                return
            with conn:
                try:
                    conn.settimeout(1.0)
                    data = conn.recv(64)
                    if data == TOKEN:
                        if self.is_alive():
                            conn.sendall(b"ok")
                            self.on_show()
                        else:
                            conn.sendall(b"hung")
                    elif data == QUIT and self.on_quit:
                        conn.sendall(b"ok")
                        self.on_quit()
                except OSError:
                    pass

    def close(self) -> None:
        self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)  # wakes a blocked accept() on Linux
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
