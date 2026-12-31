"""2.2: Smart Clean, vocabulary suggestions, config migration, live chunking, history upgrade."""

import ast
import importlib
import json
import pathlib
import sqlite3

import numpy as np
import pytest

from claude_dictate import config as config_mod
from claude_dictate import textclean
from claude_dictate.history import SCHEMA, History, speed_summary
from claude_dictate.live import find_cut
from claude_dictate.recorder import Recorder
from claude_dictate.vocab import suggest


# ---------------------------------------------------------------- Smart Clean
@pytest.mark.parametrize("text", [
    "Quero que você adicione um botão de help na barra lateral.",      # "um" is an article, not a filler
    "Mova a sessão Data Protection para a posição de última sessão.",
    "O que que é isso?",                                               # normal Portuguese repetition
    "Check the deploy pipeline before the release.",
])
def test_clean_transcripts_skip_claude(text):
    need, why = textclean.needs_claude(text)
    assert not need, why


@pytest.mark.parametrize("text,reason", [
    ("manda na terça quer dizer na quarta", "self-correction"),
    ("então tipo assim a gente precisa ver isso", "fillers"),
    ("eu acho que, né, devia funcionar", "fillers"),
    ("éé eu queria saber", "fillers"),
    ("the the button is broken", "repeated"),
    ("eu queria... sei lá", "hesitation"),
    ("x" * 301, "long"),
])
def test_messy_transcripts_use_claude(text, reason):
    need, why = textclean.needs_claude(text)
    assert need and why.startswith(reason)


def test_light_clean():
    assert textclean.light_clean("  verifique  o deploy ") == "Verifique o deploy."
    assert textclean.light_clean("Já foi?") == "Já foi?"
    assert textclean.light_clean("ok , feito") == "Ok, feito."
    assert textclean.light_clean("") == ""


# ---------------------------------------------------------------- vocabulary suggestions
def test_vocab_suggestions():
    rows = [{"raw": "faz o comit da main e o fete", "final": "Faz o commit da main e o fetch"},
            {"raw": "na real o botão upload do ESP32-C3", "final": "Na verdade, o botão Upload do ESP32-C3"}]
    terms = [t for t, _ in suggest(rows)]
    assert "ESP32-C3" in terms and "commit" in terms and "fetch" in terms
    assert "verdade" not in terms  # a synonym, not a misspelling
    assert "ESP32-C3" not in [t for t, _ in suggest(rows, existing=["esp32-c3"])]


# ---------------------------------------------------------------- config migration
def test_v2_config_upgrades_old_defaults_only(tmp_path):
    old = json.loads(json.dumps(config_mod.DEFAULTS))
    old["config_version"] = 2
    old["whisper_model"] = "small"
    for m in old["modes"].values():
        m.pop("smart_skip", None)
    old["modes"]["clean"]["prompt"] = config_mod.OLD_DEFAULT_PROMPTS["clean"]
    old["modes"]["email"]["prompt"] = "my own email prompt"
    p = tmp_path / "config.json"
    p.write_text(json.dumps(old))
    cfg = config_mod.load_config(p)
    assert cfg["config_version"] == config_mod.DEFAULTS["config_version"]
    assert cfg["whisper_model"] == "auto"
    assert cfg["modes"]["clean"]["prompt"] == config_mod.CLEAN_PROMPT
    assert cfg["modes"]["clean"]["smart_skip"] is True
    assert cfg["modes"]["message"]["smart_skip"] is False
    assert cfg["modes"]["email"]["prompt"] == "my own email prompt"
    assert cfg["claude_prewarm"] and cfg["claude_safe_mode"] and cfg["stream_transcription"]


def test_user_choices_survive_migration(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"config_version": 2, "whisper_model": "medium",
                             "modes": {"clean": {"label": "Clean", "prompt": "custom"}}}))
    cfg = config_mod.load_config(p)
    assert cfg["whisper_model"] == "medium" and cfg["modes"]["clean"]["prompt"] == "custom"


# ---------------------------------------------------------------- recorder + live chunking
def _speech(s, seed=0):
    return (np.random.default_rng(seed).standard_normal(int(s * 16000)) * 0.1).astype(np.float32)


def _quiet(s):
    return (np.random.default_rng(9).standard_normal(int(s * 16000)) * 0.001).astype(np.float32)


def test_recorder_buffer_and_voice_tracking():
    r = Recorder(silence_threshold=0.01)
    r._reset()
    for block in np.split(np.concatenate([_speech(2), _quiet(1)]), 30):
        r._append(block)
    assert r.samples == 48000 and r.heard_voice
    assert abs(r.seconds_since_voice() - 1.0) < 0.15
    assert r.audio_since(32000).size == 16000
    assert r.stop().size == 48000


def test_find_cut_prefers_last_pause_after_min():
    audio = np.concatenate([_speech(4), _quiet(0.8), _speech(3), _quiet(0.7), _speech(2)])
    cut = find_cut(audio, 6, 25, use_vad=False)
    assert 7.8 * 16000 < cut < 8.5 * 16000
    assert find_cut(audio[: 5 * 16000], 6, 25, use_vad=False) is None


def test_find_cut_never_splits_continuous_speech_before_max():
    assert find_cut(_speech(12), 6, 25, use_vad=False) is None
    forced = find_cut(_speech(26), 6, 25, use_vad=False)
    assert 20 * 16000 <= forced <= 26 * 16000


# ---------------------------------------------------------------- history upgrade
def test_history_upgrades_old_database(tmp_path):
    db = sqlite3.connect(tmp_path / "history.db")
    db.execute(SCHEMA)
    db.execute("INSERT INTO entries (ts, mode, raw, final, process_seconds) VALUES (1, 'clean', 'a', 'A', 4.0)")
    db.commit()
    db.close()
    h = History(tmp_path)
    h.add(mode="clean", raw="b", final="B", process_seconds=1.0, claude_mode="warm", whisper_seconds=0.2,
          claude_seconds=0.7, paste_seconds=0.03)
    rows = h.list()
    assert rows[0]["claude_mode"] == "warm" and rows[1]["claude_mode"] is None
    summary = speed_summary(rows)
    assert summary["count"] == 2 and summary["by_mode"]["warm"] == (1, 1.0)


# ---------------------------------------------------------------- code health
def test_lazy_imports_in_ui_pages_resolve():
    """Imports inside functions only run on a click; make sure each one points somewhere real."""
    pages = pathlib.Path(__file__).resolve().parent.parent / "claude_dictate" / "ui" / "pages"
    for path in pages.glob("*.py"):
        package = "claude_dictate.ui.pages"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level:
                name = importlib.util.resolve_name("." * node.level + (node.module or ""), package)
                assert importlib.util.find_spec(name) is not None, f"{path.name}: {name}"
