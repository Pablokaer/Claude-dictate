import socket
import sys
import time

import numpy as np
import pytest

from claude_dictate import single_instance
from claude_dictate.transcriber import Transcriber, is_gpu_error


def test_gpu_error_detection():
    assert is_gpu_error(RuntimeError("Library cublas64_12.dll is not found or cannot be loaded"))
    assert is_gpu_error(RuntimeError("Could not load library cudnn_ops64_9.dll"))
    assert not is_gpu_error(ValueError("bad audio"))


def test_transcriber_falls_back_to_cpu_on_cublas_error(monkeypatch):
    t = Transcriber({"whisper_model": "tiny", "whisper_device": "auto", "whisper_compute_type": "auto",
                     "language": "pt", "vocabulary": []}, on_fallback=lambda m: msgs.append(m))
    msgs = []
    t.model, t.device, t.loaded_key = object(), "cuda", t._key()
    calls = {"n": 0}

    class Seg:
        text = " olá "

    class Info:
        language, duration = "pt", 1.0

    def fake_run(audio, language, task, prompt, on_segment=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        return [Seg()], Info()

    monkeypatch.setattr(t, "_run", fake_run)
    monkeypatch.setattr(t, "_load_cpu", lambda name: setattr(t, "device", "cpu"))
    assert t.transcribe(np.zeros(16000, np.float32)) == "olá"
    assert t.device == "cpu" and msgs and "CPU" in msgs[0]


def test_single_instance_show_and_quit(monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(single_instance, "PORT", port)
    shown, quit_ = [], []
    srv = single_instance.InstanceServer(lambda: shown.append(1), lambda: quit_.append(1))
    try:
        assert single_instance.notify_running_instance() == "ok"
        assert single_instance.notify_running_instance(single_instance.QUIT) == "ok"
        deadline = time.time() + 3  # the server answers first, then runs the callback
        while (shown != [1] or quit_ != [1]) and time.time() < deadline:
            time.sleep(0.01)
        assert shown == [1] and quit_ == [1]
    finally:
        srv.close()
    assert not single_instance.notify_running_instance()


def test_icon_renders(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_DICTATE_HOME", str(tmp_path))
    from claude_dictate import shortcuts

    path = shortcuts.icon_path()
    assert path.exists() and path.stat().st_size > 1000
    assert shortcuts.make_icon_image("recording", 32).size == (32, 32)
    # fallback drawing still works if the assets are missing
    monkeypatch.setattr(shortcuts, "ASSETS", tmp_path / "missing")
    assert shortcuts.make_icon_image("recording", 48).size == (48, 48)


def test_resolve_npm_shim_to_node_script(tmp_path):
    from claude_dictate.claude_formatter import resolve_command

    script = tmp_path / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js"
    script.parent.mkdir(parents=True)
    script.write_text("")
    (tmp_path / "node.exe").write_text("")
    shim = tmp_path / "claude.cmd"
    shim.write_text('@ECHO off\r\nIF EXIST "%dp0%\\node.exe" (\r\n  SET "_prog=%dp0%\\node.exe"\r\n)\r\n'
                    'endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  '
                    '"%dp0%\\node_modules\\@anthropic-ai\\claude-code\\cli.js" %*\r\n')
    cmd = resolve_command(str(shim))
    assert cmd == [str(tmp_path / "node.exe"), str(script)]


def test_resolve_npm_shim_to_native_exe(tmp_path):
    from claude_dictate.claude_formatter import resolve_command

    exe = tmp_path / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    shim = tmp_path / "claude.cmd"
    shim.write_text('"%dp0%\\node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe"   %*\r\n')
    assert resolve_command(str(shim)) == [str(exe)]
    assert resolve_command("C:/x/claude.exe") == ["C:/x/claude.exe"]


@pytest.mark.skipif(sys.platform == "win32", reason="uses POSIX sh")
def test_run_process_timeout_returns_even_with_grandchild_holding_pipes():
    import subprocess
    import time

    from claude_dictate.claude_formatter import run_process

    t0 = time.time()
    try:
        # the shell starts a grandchild that inherits stdout and outlives the timeout
        run_process(["sh", "-c", "sleep 30 & sleep 30"], timeout=1)
        raise AssertionError("expected timeout")
    except subprocess.TimeoutExpired:
        pass
    assert time.time() - t0 < 8


@pytest.mark.skipif(sys.platform == "win32", reason="uses POSIX cat")
def test_run_process_passes_stdin():
    from claude_dictate.claude_formatter import run_process

    res = run_process(["cat"], input="olá", timeout=5)
    assert res.returncode == 0 and res.stdout == "olá"


def test_frozen_and_old_instances_are_detected(monkeypatch):
    import socket
    import threading

    from claude_dictate import single_instance

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(single_instance, "PORT", port)
    srv = single_instance.InstanceServer(lambda: None, None, is_alive=lambda: False)
    try:
        assert single_instance.notify_running_instance() == "hung"
    finally:
        srv.close()

    # an old version: accepts the connection but never answers the new token
    old = socket.socket()
    old.bind(("127.0.0.1", 0))
    monkeypatch.setattr(single_instance, "PORT", old.getsockname()[1])
    old.listen(1)

    def serve():
        conn, _ = old.accept()
        conn.recv(64)
        conn.close()

    threading.Thread(target=serve, daemon=True).start()
    try:
        assert single_instance.notify_running_instance() == "stale"
    finally:
        old.close()


def test_packaged_icons_are_complete():
    from PIL import Image

    from claude_dictate import shortcuts

    ico = shortcuts.icon_path()
    assert ico == shortcuts.asset("claude-dictate.ico")
    sizes = set(Image.open(ico).info["sizes"])
    assert {(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)} <= sizes
    for state in ("idle", "recording", "processing", "loading"):
        assert shortcuts.make_icon_image(state, 32).size == (32, 32)
    assert shortcuts.make_icon_image("brand", 256).size == (256, 256)


def test_shortcut_script_sets_icon_and_app_id(tmp_path):
    from claude_dictate import shortcuts

    script = shortcuts.shortcut_script(tmp_path / "Claude Dictate.lnk", "-m claude_dictate --background")
    assert "IconLocation" in script and "claude-dictate.ico,0" in script
    assert "'-m claude_dictate --background'" in script
    assert "SetAppId(" in script and shortcuts.APP_ID in script
    assert "\n'@\n" in script  # here-string terminator must start its own line


def test_launcher_replaces_an_older_running_copy(tmp_path, monkeypatch):
    import socket
    import threading
    import time

    from claude_dictate import single_instance as si

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(si, "PORT", port)
    info = tmp_path / "running.json"
    assert si.replace_older_instance("2.2.0", info) == "none"

    quit_calls = []
    holder = {}

    def on_quit():  # like the old app: quits shortly after being asked
        quit_calls.append(1)
        threading.Timer(0.3, holder["srv"].close).start()

    holder["srv"] = si.InstanceServer(lambda: None, on_quit)  # an older version: no running.json
    t0 = time.time()
    assert si.replace_older_instance("2.2.0", info) == "replaced"
    assert quit_calls == [1] and time.time() - t0 < 5
    assert not si.instance_running()

    with socket.socket() as s:  # a fresh port: the old one can sit in TIME_WAIT on Linux
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(si, "PORT", s.getsockname()[1])
    srv = si.InstanceServer(lambda: None, lambda: None)
    try:
        si.write_running_info(info, "2.2.0")  # same version running: leave it alone
        assert si.replace_older_instance("2.2.0", info) == "same"
        si.clear_running_info(info)
        assert not info.exists()
    finally:
        srv.close()


def test_notify_tells_nothing_running_from_hung(monkeypatch):
    import socket

    from claude_dictate import single_instance as si

    def no_listener(*a, **k):  # what Windows does when nothing listens: the connect times out
        raise socket.timeout("timed out")

    monkeypatch.setattr(si.socket, "create_connection", no_listener)
    assert si.notify_running_instance() is None
    assert si.instance_running() is False
    monkeypatch.undo()

    with socket.socket() as frozen:  # listening but never answering: a frozen copy
        frozen.bind(("127.0.0.1", 0))
        frozen.listen(1)
        monkeypatch.setattr(si, "PORT", frozen.getsockname()[1])
        monkeypatch.setattr(si, "REPLY_TIMEOUT", 0.3)
        assert si.notify_running_instance() == "hung"


def test_decode_file_works_with_any_pyav(monkeypatch):
    pytest.importorskip("av")
    pytest.importorskip("faster_whisper")
    from pathlib import Path

    import faster_whisper.audio as fw_audio

    from claude_dictate.transcriber import decode_file

    wav = Path(__file__).parent / "data" / "hello.wav"
    normal = decode_file(wav)
    assert normal.dtype == np.float32 and 3.0 < len(normal) / 16000 < 4.0

    def old_decode(*a, **k):  # what faster-whisper 1.2.1 does with PyAV 19
        raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")

    monkeypatch.setattr(fw_audio, "decode_audio", old_decode)
    fallback = decode_file(wav)
    assert abs(len(fallback) - len(normal)) < 1600 and float(np.abs(fallback).max()) > 0.1
