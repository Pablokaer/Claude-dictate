"""Configuration: built-in defaults merged with the user's config.json in the data folder."""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Per-user folder for config, history, recordings and logs."""
    env = os.environ.get("CLAUDE_DICTATE_HOME")
    if env:
        d = Path(env)
    elif sys.platform == "win32":
        d = Path(os.environ.get("APPDATA", Path.home())) / "ClaudeDictate"
    elif sys.platform == "darwin":
        d = Path.home() / "Library" / "Application Support" / "ClaudeDictate"
    else:
        d = Path.home() / ".claude-dictate"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return Path(os.environ.get("CLAUDE_DICTATE_CONFIG", data_dir() / "config.json"))


LANGUAGES = {
    None: "Auto-detect", "pt": "Portuguese", "en": "English", "es": "Spanish", "fr": "French",
    "de": "German", "it": "Italian", "nl": "Dutch", "ga": "Irish", "pl": "Polish", "ru": "Russian",
    "uk": "Ukrainian", "tr": "Turkish", "ar": "Arabic", "hi": "Hindi", "ja": "Japanese",
    "ko": "Korean", "zh": "Chinese", "sv": "Swedish", "da": "Danish", "no": "Norwegian",
    "fi": "Finnish", "cs": "Czech", "ro": "Romanian", "el": "Greek", "he": "Hebrew",
}

WHISPER_MODELS = {
    "auto": "Auto - Large v3 Turbo on an NVIDIA GPU, Small on the CPU",
    "tiny": "Tiny - 75 MB, fastest, lowest accuracy",
    "base": "Base - 145 MB, very fast",
    "small": "Small - 480 MB, good balance (CPU friendly)",
    "medium": "Medium - 1.5 GB, more accurate",
    "large-v3-turbo": "Large v3 Turbo - 1.6 GB, best speed/accuracy on GPU",
    "large-v3": "Large v3 - 3 GB, most accurate, slowest",
    "distil-large-v3": "Distil Large v3 - 1.5 GB, fast, English only",
}

CLAUDE_MODELS = ["haiku", "sonnet", "opus", "fable"]

EMPTY_CONTEXT = {"selected_text": False, "clipboard": False, "app": False}


def _mode(label, prompt=None, use_claude=True, kind="dictation", context=None, **extra):
    m = {
        "label": label,
        "kind": kind,                 # dictation | command
        "use_claude": use_claude,
        "prompt": prompt or "",
        "claude_model": None,         # None = default from Models tab
        "language": "__default__",    # "__default__" = global language; None = auto-detect
        "translate": False,           # Whisper translate-to-English (no Claude needed)
        "hotkey": "",                 # optional hotkey that dictates straight into this mode
        "auto_apps": [],              # e.g. ["outlook.exe"]: auto-select this mode in those apps
        "context": dict(EMPTY_CONTEXT, **(context or {})),
        "press_enter": False,         # press Enter after pasting (chat apps)
        "smart_skip": False,          # skip Claude when the transcript is already clean (faster)
    }
    m.update(extra)
    return m


CLEAN_PROMPT = """Make the smallest edits that turn this dictation into clean written text:
- Fix punctuation and capitalisation.
- Remove filler words and hesitations (um, uh, éé, hum, tipo assim, né, sabe) and accidental repetitions.
- When the speaker corrects themselves ("não, quer dizer...", "ou melhor", "I mean"), keep only the final version.
- Fix obvious speech-recognition mistakes, especially English technical terms said inside another language.
Do NOT rephrase, swap words for synonyms, reorder sentences, summarise, translate or add anything.
Keep the speaker's own words, tone and language.

Examples (transcript -> output):
"então tipo eu queria saber se a reunião de amanhã ainda tá de pé né às três da tarde"
-> Eu queria saber se a reunião de amanhã ainda tá de pé às três da tarde.
"manda o relatório na terça não quer dizer na quarta"
-> Manda o relatório na quarta.
"na real o botão upload deveria abrir um pop-up"
-> Na real, o botão Upload deveria abrir um pop-up.
"verifique se precisamos fazer fete da main e depois um comit"
-> Verifique se precisamos fazer fetch da main e depois um commit."""

# Prompt Master: turns a rambling request into a sharp, paste-ready prompt for an AI tool. Inspired by
# the "prompt-master" Claude skill (nidhinjs/prompt-master): find the real intent, cut the waste, shape it
# for the tool it's going to, and never invent details.
PROMPT_MASTER_PROMPT = """Turn this dictation into a sharp, ready-to-paste prompt for an AI tool. You are rewriting the speaker's request, not carrying it out.

1. Find the real request. Work out silently: the task, the target tool, the material it works on, the context, the audience, constraints, the output wanted and how to tell it is done. Use only what the speaker said and what the context shows.
2. Clean and reorganise. Remove fillers, repetitions, false starts and anything said twice. When the speaker corrects themselves, keep only the final version. Merge scattered remarks about the same point and put everything in a logical order: goal first, then details. Turn vague verbs and complaints into concrete instructions ("it's broken" -> what fails and when) without adding facts.
3. Shape it for the target. If the speaker names a tool (Claude, ChatGPT, Gemini, Claude Code, Cursor, Copilot, Codex, Midjourney...), write for that tool. Otherwise infer it from the active app and window title in the context; otherwise write for a general chat assistant.
- Chat assistants: open with the goal in one sentence, then short labelled parts only for what the speaker actually gave, e.g. Context:, Requirements:, Constraints:, Output: (format, length, language), Done when:. For long or mixed material, XML tags such as <context> or <code> inside the prompt are fine.
- Coding agents (Claude Code, Cursor, Copilot, Codex, a terminal or code editor): the current state, the change wanted, the files, paths, commands or errors mentioned, what must not change, to ask before deleting files, adding dependencies or changing schemas, to keep to the requested change, and a "Done when" check (tests pass, it builds, the behaviour works).
- Image generators: Midjourney gets comma-separated descriptors with parameters at the end; ChatGPT/DALL-E images get one descriptive paragraph; Stable Diffusion gets weighted terms plus a negative prompt.
4. Keep every detail the speaker gave: names, numbers, file names, examples, tone. Never invent requirements, facts, file names, versions or numbers. If something essential is missing, end the prompt with one line asking the AI to check that point with the user before starting.
5. Make every word count. No "You are a world-class..." intro unless the expertise changes the result, no padding or politeness formulas, no "think step by step", and positive instructions rather than long lists of don'ts. A short request stays short: one clear sentence or two.

Write the prompt in the language the speaker used, keeping technical terms in English. Use plain text with simple "- " bullets (no Markdown headings or bold), so it pastes cleanly anywhere. Output only the prompt."""

# The "AI prompt" mode that versions before 2.4 shipped; an unchanged one becomes Prompt Master.
OLD_PROMPT_MODE = (
    "Rewrite the transcript as a clear, well-structured prompt for an AI assistant: state the goal "
    "first, then requirements as a short bullet list. Keep every detail the speaker gave and their "
    "language. Do not answer or carry out the prompt."
)

# Prompts shipped by earlier versions: a saved mode still using one is upgraded automatically.
OLD_DEFAULT_PROMPTS = {
    "clean": (
        "Fix punctuation, capitalisation and obvious speech-to-text mistakes. Remove filler words "
        "(um, uh, tipo, né, então...), false starts and repeated words. When the speaker corrects "
        "themselves ('no, I mean...'), keep only the corrected version. Keep the speaker's wording, "
        "tone and language; do not summarise or add content."
    ),
}

DEFAULT_MODES: dict[str, dict[str, Any]] = {
    "voice": _mode("Voice (raw transcript)", use_claude=False),
    "clean": _mode("Clean", CLEAN_PROMPT, smart_skip=True),
    "super": _mode(
        "Super (context-aware)",
        "Clean up the dictation (punctuation, fillers, self-corrections) and adapt its format to "
        "where it will be pasted, using the context: an email client gets email formatting, a chat "
        "app a short message, a code editor or terminal precise technical wording. If text was "
        "selected, use it to understand names, terms and the topic. Keep the speaker's language.",
        context={"selected_text": True, "app": True, "clipboard": False},
    ),
    "message": _mode(
        "Message",
        "Turn the transcript into a clear, friendly chat message. Fix grammar and punctuation, remove "
        "fillers, split into short paragraphs if long. Keep it casual and concise. Keep the speaker's language.",
        auto_apps=["slack.exe", "teams.exe", "ms-teams.exe", "whatsapp.exe", "discord.exe", "telegram.exe",
                   "slack", "microsoft teams", "msteams", "whatsapp", "discord", "telegram", "messages"],
    ),
    "email": _mode(
        "Email",
        "Format the transcript as a professional email body: greeting, well-structured paragraphs and "
        "a closing. Fix grammar, remove fillers, keep every point the speaker made. Do not invent names, "
        "dates or facts; use a generic greeting if no name was spoken. Keep the speaker's language.",
        auto_apps=["outlook.exe", "olk.exe", "thunderbird.exe", "microsoft outlook", "mail", "thunderbird"],
    ),
    "edit": _mode(
        "Edit selection (voice command)",
        "Apply the spoken instruction to the selected text, e.g. 'make it more formal', 'translate to "
        "English', 'turn into bullet points', 'fix the grammar'.",
        kind="command",
        context={"selected_text": True, "app": True, "clipboard": False},
    ),
    "english": _mode(
        "Translate to English",
        "Translate the transcript into natural, fluent English. Fix grammar and remove fillers. Keep "
        "technical terms and names as spoken.",
    ),
    # Sonnet: rewriting a whole request well is worth a few more seconds than Haiku takes.
    "prompt": _mode("Prompt Master", PROMPT_MASTER_PROMPT, claude_model="sonnet",
                    context={"app": True, "selected_text": False, "clipboard": False}),
}

DEFAULTS: dict[str, Any] = {
    "config_version": 4,

    # Hotkeys (keyboard library syntax). Empty string = disabled.
    "hotkey_toggle": "ctrl+space",
    "hotkey_cancel": "esc",
    "hotkey_cycle_mode": "ctrl+alt+space",
    "hotkey_paste_last": "ctrl+alt+v",
    "hotkey_improve_selection": "ctrl+alt+p",   # rewrite the selected text with improve_selection_mode
    "improve_selection_mode": "prompt",
    "hotkey_settings": "",
    "suppress_hotkey": True,
    "record_behavior": "toggle",         # toggle | hold (push-to-talk) | hybrid (tap = toggle, hold = push-to-talk)
    "hybrid_hold_ms": 400,

    # Speech-to-text (local, faster-whisper)
    "whisper_model": "auto",             # auto = large-v3-turbo on an NVIDIA GPU, small on CPU
    "whisper_device": "auto",            # auto | cpu | cuda
    "whisper_compute_type": "auto",
    "language": "pt",                    # ISO code, or None to auto-detect
    "beam_size": 5,
    "vad_filter": True,
    "vocabulary": [],
    "replacements": [],                  # [{"from": "cloud code", "to": "Claude Code"}]
    "stream_transcription": True,        # transcribe finished sentences while you are still speaking
    "stream_min_chunk_seconds": 6.0,
    "stream_max_chunk_seconds": 25.0,
    "long_audio_batched_seconds": 60,    # batched (faster) Whisper for longer audio

    # Audio
    "sample_rate": 16000,
    "input_device": None,
    "max_record_seconds": 300,
    "min_record_seconds": 0.4,
    "auto_stop_silence_seconds": 30,     # stop and paste after this much silence; 0 = never
    "silence_threshold": 0.01,           # input level (RMS) below which audio counts as silence

    # Claude (Claude Code CLI = your Pro/Max subscription)
    "mode": "clean",
    "auto_mode_by_app": True,
    "claude_path": None,
    "claude_model": "haiku",
    "claude_timeout_seconds": 60,
    "claude_extra_args": ["--strict-mcp-config", "--no-session-persistence", "--tools", ""],
    "use_subscription_only": True,
    "fallback_to_raw_on_error": True,
    "claude_prewarm": True,              # start Claude when recording starts, so it's ready when you stop
    "claude_streaming": True,            # talk to the CLI over stream-json (needed for pre-warming)
    "claude_safe_mode": True,            # skip your Claude Code CLAUDE.md, plugins, hooks and MCP for dictation
    "smart_skip_max_chars": 300,         # Smart Clean only skips Claude for transcripts up to this length

    # Output
    "output_method": "paste",            # paste | type
    "restore_clipboard": True,
    "add_trailing_space": False,

    # Interface
    "show_overlay": True,
    "overlay_position": "bottom",        # bottom | top
    "sounds": True,
    "notifications": True,
    "theme": "dark",                     # dark | light
    "launch_at_startup": False,

    # History
    "history_enabled": True,
    "history_limit": 500,
    "keep_audio": False,

    "modes": DEFAULT_MODES,
}

# macOS: Ctrl+Space / Ctrl+Option+Space switch the keyboard input source there, so use Option.
MAC_HOTKEYS = {"hotkey_toggle": "alt+space", "hotkey_cycle_mode": "alt+shift+space"}
if sys.platform == "darwin":
    DEFAULTS.update(MAC_HOTKEYS)


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def normalize_mode(spec: dict[str, Any], key: str | None = None) -> dict[str, Any]:
    """Fill in any field a mode from an older or hand-written config is missing.
    Built-in modes take missing fields from their own defaults (e.g. Clean gets smart_skip=True)."""
    base = copy.deepcopy(DEFAULT_MODES[key]) if key in DEFAULT_MODES else _mode(spec.get("label", "Mode"))
    merged = _merge(base, spec)
    merged["context"] = dict(EMPTY_CONTEXT, **(spec.get("context") or {}))
    if merged.get("kind") not in ("dictation", "command"):
        merged["kind"] = "dictation"
    return merged


def _migrate_legacy(path: Path) -> None:
    """v1 kept config.json next to the code; move it into the data folder once."""
    legacy = PROJECT_DIR / "config.json"
    if not path.exists() and legacy.exists() and legacy.resolve() != path.resolve():
        try:
            shutil.copy(legacy, path)
        except OSError:
            pass


def load_config(path: Path | None = None) -> dict[str, Any]:
    path = Path(path) if path else config_path()
    if path == config_path():
        _migrate_legacy(path)
    cfg = copy.deepcopy(DEFAULTS)
    if path.exists():
        with open(path, encoding="utf-8") as fh:
            user = json.load(fh)
        user = {k: v for k, v in user.items() if not k.startswith("_")}
        # When the user saved their own mode list, it replaces the defaults (so deletions stick).
        user_modes = user.pop("modes", None)
        version = user.get("config_version", 1)
        cfg = _merge(cfg, user)
        if user_modes:
            if version >= 2:
                cfg["modes"] = user_modes
            else:  # v1 configs only listed extra modes
                cfg["modes"] = {**cfg["modes"], **user_modes}
        if version < 3:
            _migrate_to_v3(cfg)
        if version < 4:
            _migrate_to_v4(cfg)
    cfg["modes"] = {k: normalize_mode(v, k) for k, v in cfg["modes"].items()} or copy.deepcopy(DEFAULT_MODES)
    if cfg["mode"] not in cfg["modes"]:
        cfg["mode"] = next(iter(cfg["modes"]))
    cfg["config_version"] = 4
    return cfg


def _migrate_to_v3(cfg: dict[str, Any]) -> None:
    """Upgrade values still at an old default; anything the user changed is kept."""
    if cfg.get("whisper_model") == "small":
        cfg["whisper_model"] = "auto"
    for key, old_prompt in OLD_DEFAULT_PROMPTS.items():
        spec = cfg["modes"].get(key)
        if spec and (spec.get("prompt") or "").strip() == old_prompt:
            spec["prompt"] = DEFAULT_MODES[key]["prompt"]


def _migrate_to_v4(cfg: dict[str, Any]) -> None:
    """2.4: an unchanged "AI prompt" mode becomes Prompt Master (prompt, label, model, app context)."""
    spec = cfg["modes"].get("prompt")
    if not spec or (spec.get("prompt") or "").strip() != OLD_PROMPT_MODE:
        return
    new = DEFAULT_MODES["prompt"]
    spec["prompt"] = new["prompt"]
    if spec.get("label") == "AI prompt":
        spec["label"] = new["label"]
    if not spec.get("claude_model"):
        spec["claude_model"] = new["claude_model"]
    spec["context"] = dict(spec.get("context") or {}, app=True)


def save_config(cfg: dict[str, Any], path: Path | None = None) -> None:
    path = Path(path) if path else config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def save_mode(mode: str, path: Path | None = None) -> None:
    path = Path(path) if path else config_path()
    data: dict[str, Any] = {}
    if path.exists():
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    data["mode"] = mode
    save_config(data, path)


def mode_language(cfg: dict[str, Any], mode: dict[str, Any]):
    lang = mode.get("language", "__default__")
    return cfg.get("language") if lang == "__default__" else lang


def mode_claude_model(cfg: dict[str, Any], mode: dict[str, Any]) -> str:
    return mode.get("claude_model") or cfg.get("claude_model") or "haiku"
