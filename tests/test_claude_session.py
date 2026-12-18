"""The stream-json / pre-warm path, against a fake `claude` executable."""

import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

from claude_dictate import claude_formatter as cf
from claude_dictate import config as config_mod
from claude_dictate.claude_formatter import ClaudeError, format_with_claude, start_session

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="fake CLI is a POSIX script")

FAKE = Path(__file__).with_name("fake_claude.py")


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    FAKE.chmod(FAKE.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setattr(cf, "_UNSUPPORTED", set())
    log = tmp_path / "argv.log"
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    c = config_mod.load_config(tmp_path / "none.json")
    c["claude_path"] = str(FAKE)
    c["claude_timeout_seconds"] = 20
    c["_log"] = log
    return c


def calls(cfg):
    return [json.loads(line) for line in cfg["_log"].read_text().splitlines()]


def test_stream_json_cold_call(cfg):
    info = {}
    out = format_with_claude("olá mundo", "Fix it", cfg, info=info)
    assert out == "Clean: olá mundo"
    assert info["warm"] is False
    argv = calls(cfg)[0]
    assert "--input-format" in argv and "stream-json" in argv and "--verbose" in argv
    assert "--safe-mode" in argv and "--system-prompt-file" in argv
    assert all("\n" not in a for a in argv)


def test_prewarmed_session_hides_startup(cfg, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_INIT_DELAY", "1.5")
    session = start_session(cfg, "Fix it")  # recording starts
    time.sleep(2.0)                          # ... user speaks ...
    info = {}
    t0 = time.time()
    out = format_with_claude("texto", "Fix it", cfg, session=session, info=info)
    elapsed = time.time() - t0
    assert out == "Clean: texto" and info["warm"] is True
    assert elapsed < 1.0, f"pre-warmed call took {elapsed:.2f}s"
    # cold for comparison
    t0 = time.time()
    format_with_claude("texto", "Fix it", cfg)
    assert time.time() - t0 >= 1.5


def test_session_for_other_mode_is_replaced(cfg):
    session = start_session(cfg, "Mode A")
    time.sleep(0.5)  # let it start (and log its argv)
    info = {}
    out = format_with_claude("x", "Mode B", cfg, session=session, info=info)
    assert out == "Clean: x" and info["warm"] is False
    assert len(calls(cfg)) == 2  # the warm one was discarded, a fresh one answered


def test_safe_mode_falls_back_when_cli_is_too_old(cfg, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_REJECT", "--safe-mode")
    session = start_session(cfg, "Fix it")
    time.sleep(0.3)  # the warm process dies on the unknown option
    assert format_with_claude("abc", "Fix it", cfg, session=session) == "Clean: abc"
    assert "--safe-mode" in cf._UNSUPPORTED
    assert "--safe-mode" not in calls(cfg)[-1]
    # remembered: the next call doesn't try it again
    format_with_claude("def", "Fix it", cfg)
    assert "--safe-mode" not in calls(cfg)[-1]


def test_stream_json_unsupported_falls_back_to_text_mode(cfg, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_REJECT", "--input-format")
    assert format_with_claude("abc", "Fix it", cfg) == "Clean: abc"
    assert "--input-format" not in calls(cfg)[-1]
    assert start_session(cfg, "Fix it") is None  # pre-warming switches itself off


def test_error_result_raises(cfg, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_ERROR", "You've hit your limit")
    with pytest.raises(ClaudeError, match="limit"):
        format_with_claude("abc", "Fix it", cfg)


def test_unused_session_is_killed_without_a_request(cfg, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_INIT_DELAY", "30")
    session = start_session(cfg, "Fix it")
    session.close()
    deadline = time.time() + 5
    while session.proc.poll() is None and time.time() < deadline:
        time.sleep(0.05)
    assert session.proc.poll() is not None


def test_timeout_kills_the_process(cfg, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_INIT_DELAY", "30")
    cfg["claude_timeout_seconds"] = 1
    t0 = time.time()
    with pytest.raises(ClaudeError, match="timed out"):
        format_with_claude("abc", "Fix it", cfg)
    assert time.time() - t0 < 5


def test_prewarm_can_be_disabled(cfg):
    cfg["claude_prewarm"] = False
    assert start_session(cfg, "Fix it") is None


def test_text_mode_when_streaming_disabled(cfg):
    cfg["claude_streaming"] = False
    assert format_with_claude("abc", "Fix it", cfg) == "Clean: abc"
    assert "--input-format" not in calls(cfg)[-1]
    assert os.path.exists(cfg["_log"])
