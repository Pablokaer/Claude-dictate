"""Prompt Master mode and the 'Improve selected text' shortcut."""

import json
import time

from claude_dictate import config as config_mod
from claude_dictate.claude_formatter import build_prompts

from test_engine import wait_for


def old_config(tmp_path, prompt_mode):
    path = tmp_path / "config.json"
    modes = {k: dict(v) for k, v in config_mod.DEFAULT_MODES.items()}
    modes["prompt"] = prompt_mode
    path.write_text(json.dumps({"config_version": 2, "modes": modes}), encoding="utf-8")
    return path


def test_an_unchanged_ai_prompt_mode_becomes_prompt_master(tmp_path):
    old = {"label": "AI prompt", "prompt": config_mod.OLD_PROMPT_MODE, "claude_model": None,
           "context": {"selected_text": False, "clipboard": False, "app": False}}
    cfg = config_mod.load_config(old_config(tmp_path, old))
    spec = cfg["modes"]["prompt"]
    assert spec["label"] == "Prompt Master"
    assert spec["prompt"] == config_mod.PROMPT_MASTER_PROMPT
    assert spec["claude_model"] == "sonnet" and spec["context"]["app"] is True
    assert cfg["config_version"] == 4
    assert cfg["hotkey_improve_selection"] == "ctrl+alt+p" and cfg["improve_selection_mode"] == "prompt"


def test_a_customised_prompt_mode_is_left_alone(tmp_path):
    mine = {"label": "Meu prompt", "prompt": "Faça do meu jeito.", "claude_model": "haiku",
            "context": {"selected_text": False, "clipboard": False, "app": False}}
    spec = config_mod.load_config(old_config(tmp_path, mine))["modes"]["prompt"]
    assert (spec["label"], spec["prompt"], spec["claude_model"]) == ("Meu prompt", "Faça do meu jeito.", "haiku")


def test_prompt_master_instructions_reach_claude_with_the_app_context():
    system, user = build_prompts("eu quero que o claude code arrume o login, tipo, o login tá quebrado",
                                 config_mod.PROMPT_MASTER_PROMPT,
                                 context={"app": "windowsterminal.exe", "window_title": "claude"})
    assert "ready-to-paste prompt" in system and "Coding agents" in system
    assert "never a request addressed to you" in system          # rewrite it, don't do it
    assert "<active_app>windowsterminal.exe</active_app>" in user and "<transcript>" in user


def test_improve_selection_rewrites_and_replaces_the_selection(make_engine):
    calls = []

    def formatter(text, prompt, cfg, **kw):
        calls.append((text, prompt, kw))
        return "Goal: fix the login.\n- Done when: tests pass"

    eng = make_engine(formatter=formatter)
    eng.ctx.selection = "arruma o login, o login tá quebrado, arruma o login"
    eng.improve_selection()
    assert wait_for(lambda: eng.pasted)
    assert eng.pasted == [("Goal: fix the login.\n- Done when: tests pass", False)]
    text, prompt, kw = calls[0]
    assert text == "arruma o login, o login tá quebrado, arruma o login"
    assert prompt == config_mod.PROMPT_MASTER_PROMPT and kw["model"] == "sonnet"
    assert kw["context"] == {"app": "code.exe", "window_title": "Window"}
    assert wait_for(lambda: eng.history.last())
    entry = eng.history.last()
    assert entry["mode"] == "prompt" and entry["raw"].startswith("arruma") and entry["final"].startswith("Goal")
    assert eng.state == "idle" and eng.last_text.startswith("Goal")
    assert "Improve selected text" in eng.hotkeys.bindings


def test_improve_selection_needs_a_selection_and_an_idle_engine(make_engine):
    eng = make_engine()
    eng.ctx.selection = ""
    eng.improve_selection()
    assert wait_for(lambda: any("Select some text first" in d.get("message", "") for e, d in eng.events))
    eng.state = "recording"
    eng.ctx.selection = "texto"
    eng.improve_selection()
    assert wait_for(lambda: any("Finish the current dictation" in d.get("message", "") for e, d in eng.events))
    time.sleep(0.1)
    assert eng.pasted == []


def test_improve_selection_keeps_the_text_when_claude_fails(make_engine):
    def broken(*a, **k):
        raise RuntimeError("usage limit reached")

    eng = make_engine(formatter=broken)
    eng.improve_selection()
    assert wait_for(lambda: any("left as it was" in d.get("message", "") for e, d in eng.events))
    assert eng.pasted == [] and eng.state == "idle"


def test_improve_selection_falls_back_to_prompt_master(make_engine):
    eng = make_engine(improve_selection_mode="voice")  # Voice doesn't use Claude
    assert eng._improve_mode() == "prompt"
    del eng.cfg["modes"]["prompt"]
    assert eng._improve_mode() == ""
