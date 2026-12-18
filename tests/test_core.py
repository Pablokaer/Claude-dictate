import json
import subprocess
import sys
import types

import numpy as np
import pytest

from claude_dictate import config as config_mod
from claude_dictate.claude_formatter import ClaudeError, build_prompts, format_with_claude
from claude_dictate.recorder import resample


# ---------- config ----------
def test_defaults_without_file(tmp_path):
    cfg = config_mod.load_config(tmp_path / "missing.json")
    # Ctrl+Space switches the input source on macOS, so the Mac default is Option+Space
    assert cfg["hotkey_toggle"] == ("alt+space" if sys.platform == "darwin" else "ctrl+space")
    assert cfg["mode"] == "clean"
    assert "voice" in cfg["modes"]


def test_user_config_merges_modes_and_ignores_comments(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({
        "_comment": "x",
        "language": None,
        "modes": {"custom": {"label": "C", "use_claude": True, "prompt": "do {braces} ok"}},
        "mode": "custom",
    }))
    cfg = config_mod.load_config(p)
    assert "_comment" not in cfg
    assert cfg["language"] is None
    assert {"voice", "clean", "custom"} <= set(cfg["modes"])
    assert cfg["mode"] == "custom"


def test_unknown_mode_falls_back(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"mode": "nope"}))
    assert config_mod.load_config(p)["mode"] == "voice"


def test_v2_saved_modes_replace_defaults_and_get_normalized(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"config_version": 2, "mode": "mine",
                             "modes": {"mine": {"label": "Mine", "prompt": "x"}}}))
    cfg = config_mod.load_config(p)
    assert list(cfg["modes"]) == ["mine"]
    assert cfg["modes"]["mine"]["context"] == config_mod.EMPTY_CONTEXT
    assert cfg["modes"]["mine"]["kind"] == "dictation"
    config_mod.save_config(cfg, p)
    assert config_mod.load_config(p) == cfg


def test_mode_language_and_model():
    cfg = {"language": "pt", "claude_model": "haiku"}
    assert config_mod.mode_language(cfg, {"language": "__default__"}) == "pt"
    assert config_mod.mode_language(cfg, {"language": None}) is None
    assert config_mod.mode_claude_model(cfg, {"claude_model": "sonnet"}) == "sonnet"
    assert config_mod.mode_claude_model(cfg, {"claude_model": None}) == "haiku"


def test_save_mode_keeps_other_keys(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"language": "en"}))
    config_mod.save_mode("email", p)
    assert json.loads(p.read_text()) == {"language": "en", "mode": "email"}


def test_replacements():
    from claude_dictate.paster import apply_replacements
    reps = [{"from": "cloud code", "to": "Claude Code"}, {"from": "", "to": "x"}]
    assert apply_replacements("Cloud Code e cloud coder", reps) == "Claude Code e cloud coder"


def test_command_prompt_puts_selection_as_data():
    system, user = build_prompts("make it formal", "g", None, {"selected_text": "hi", "app": "outlook.exe"}, "command")
    assert "<instruction>\nmake it formal\n</instruction>" in user
    assert user.count("<selected_text>") == 1
    assert "outlook.exe" in user


# ---------- Claude formatter ----------
def test_build_prompts_wraps_transcript_and_vocab():
    system, user = build_prompts("  hello world ", "Fix {it}", ["Claude"])
    assert "Fix {it}" in system and "Claude" in system
    assert user == "<transcript>\nhello world\n</transcript>"


class FakeRunner:
    def __init__(self, stdout="Olá, tudo bem?", returncode=0, stderr="", exc=None):
        self.stdout, self.returncode, self.stderr, self.exc = stdout, returncode, stderr, exc
        self.calls = []

    def __call__(self, cmd, **kw):
        idx = cmd.index("--system-prompt-file")
        with open(cmd[idx + 1], encoding="utf-8") as fh:
            kw["system_text"] = fh.read()
        self.calls.append((cmd, kw))
        if self.exc:
            raise self.exc
        return types.SimpleNamespace(stdout=self.stdout, stderr=self.stderr, returncode=self.returncode)


@pytest.fixture
def cfg(tmp_path):
    fake = tmp_path / "claude"
    fake.write_text("")
    c = config_mod.load_config(tmp_path / "none.json")
    c["claude_path"] = str(fake)
    return c


def test_model_override(cfg):
    runner = FakeRunner()
    format_with_claude("x", "y", cfg, runner=runner, model="sonnet")
    assert "sonnet" in runner.calls[0][0]


def test_format_uses_subscription_env_and_stdin(cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    runner = FakeRunner(stdout='"Olá, tudo bem?"\n')
    out = format_with_claude("ola tudo bem", "Fix it", cfg, runner=runner)
    assert out == "Olá, tudo bem?"
    cmd, kw = runner.calls[0]
    assert cmd[1] == "-p" and "--model" in cmd and "haiku" in cmd
    assert "--tools" in cmd and "" in cmd
    assert "ANTHROPIC_API_KEY" not in kw["env"]
    assert "<transcript>\nola tudo bem\n</transcript>" == kw["input"]
    assert "Fix it" in kw["system_text"]
    assert all("\n" not in a for a in cmd), "no multi-line CLI arguments"


def test_format_keeps_api_key_when_allowed(cfg, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    cfg["use_subscription_only"] = False
    runner = FakeRunner()
    format_with_claude("x", "y", cfg, runner=runner)
    assert runner.calls[0][1]["env"]["ANTHROPIC_API_KEY"] == "sk-test"


@pytest.mark.parametrize("runner,msg", [
    (FakeRunner(returncode=1, stderr="not logged in"), "not logged in"),
    (FakeRunner(stdout="   "), "empty"),
    (FakeRunner(exc=subprocess.TimeoutExpired("claude", 1)), "timed out"),
    (FakeRunner(exc=FileNotFoundError("nope")), "Could not start"),
])
def test_format_errors(cfg, runner, msg):
    with pytest.raises(ClaudeError, match=msg):
        format_with_claude("x", "y", cfg, runner=runner)


def test_missing_claude_path(cfg):
    cfg["claude_path"] = "/definitely/not/here/claude"
    with pytest.raises(ClaudeError):
        format_with_claude("x", "y", cfg, runner=FakeRunner())


# ---------- audio ----------
def test_resample_length_and_identity():
    a = np.random.rand(48000).astype(np.float32)
    out = resample(a, 48000, 16000)
    assert out.shape[0] == 16000 and out.dtype == np.float32
    assert resample(a, 16000, 16000) is not None
    assert resample(np.zeros(0, np.float32), 44100).size == 0


