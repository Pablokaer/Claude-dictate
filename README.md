# Claude Dictate

Voice dictation for any app on Windows and macOS, modeled on [superwhisper](https://superwhisper.com). Press **Ctrl+Space** (Mac: **Option+Space**), speak, and press it again. Your words are transcribed on your computer, polished by Claude with your Claude subscription, and pasted wherever your cursor is.

```
shortcut ─► record ─► shortcut ─► Whisper (local) ─► Claude (your Pro/Max plan) ─► pasted at the cursor
```

![Settings - Modes](docs/screenshots/modes.png)

| Recording indicator | Shortcuts |
|---|---|
| ![Overlay](docs/screenshots/overlay.png) | ![Shortcuts](docs/screenshots/shortcuts.png) |

## Install

Download the file for your computer from the [latest release](../../releases/latest):

| Your computer | File |
|---|---|
| Windows 10 / 11 | `Claude-Dictate-Setup-<version>-Windows.exe` |
| Mac with Apple silicon (M1 or later), macOS 14+ | `Claude-Dictate-<version>-macOS-Apple-Silicon.dmg` |
| Mac with an Intel processor, macOS 13+ | `Claude-Dictate-<version>-macOS-Intel.dmg` |

Either way you also need [Claude Code](https://claude.com/claude-code), logged in once with your Claude Pro/Max account (run `claude` in a terminal). Without it, dictation still works and pastes the plain transcript.

### Windows

Double-click the Setup file and follow the steps. Setup:

- installs to `%LOCALAPPDATA%\Programs\Claude Dictate` for your user (no administrator rights needed)
- uses your Python 3.10–3.13, or downloads and installs Python 3.12 if you don't have one
- downloads the speech-recognition libraries, plus the NVIDIA GPU libraries if you have an NVIDIA card
- creates the **Claude Dictate** icon on the Desktop and in the Start menu, and optionally starts it with Windows
- offers to install Claude Code if it's missing (run `claude` once afterwards to log in)
- registers an uninstaller in **Settings → Apps → Installed apps**

Windows may show "Windows protected your PC" because the installer isn't code-signed. Click **More info → Run anyway**.

Click the icon to open Claude Dictate. It lives in the tray (microphone icon, bottom right), and clicking the icon again opens its window.

### macOS (beta)

1. Open the DMG and drag **Claude Dictate** to **Applications**.
2. Open it. The app isn't notarized by Apple (that needs a paid developer account), so the first time macOS refuses: open **System Settings → Privacy & Security**, scroll down and click **Open Anyway**. Or, in Terminal: `xattr -dr com.apple.quarantine "/Applications/Claude Dictate.app"`.
3. Allow it in **System Settings → Privacy & Security → Accessibility** (for the shortcut and pasting) and allow the **Microphone** when asked. Settings → Pasting and sounds shows whether both are on.

It lives in the menu bar (no Dock icon). Open it again from Applications or Launchpad to show its window.

![Claude Dictate on macOS: Settings window and the menu-bar icon](docs/screenshots/macos-settings.png)

The default shortcut is **Option+Space** because macOS uses Ctrl+Space to switch keyboard languages. Whisper runs on the CPU (CTranslate2 has no Apple GPU support); if it feels slow, pick the Base model in Settings → Speech and Claude. After installing a new version, turn its Accessibility switch off and on again (macOS ties the permission to each build).

## The window

Open it from the Start menu, by left-clicking the tray icon, or with **Open Claude Dictate** in the tray menu. It has four pages:

| Page | What you can do |
|---|---|
| **Home** (opens first) | Status (ready / recording, Whisper model, Claude login), pick the mode, your main shortcuts, your last 5 dictations with **Copy**, plus **Transcribe a file** and **Test microphone** |
| **Modes** | Add, copy, delete, reorder and set the default mode. Per mode: name, type (dictation or voice command), Claude instructions, Claude model, language, Whisper translate-to-English, its own shortcut, apps that switch to it automatically, context (app, selected text, clipboard), press Enter after pasting, and a **Try it** box |
| **History** | Every dictation, searchable, with how long you waited and where the time went (Whisper / Claude / paste). Final vs. raw text, copy, delete, re-process with another mode. **Transcribe a file...** opens a window for MP3/WAV/M4A/MP4/MKV... files: transcribed locally with live progress, optional mode formatting, copy or save as .txt |
| **Settings** | One page: **Shortcuts** (change any shortcut by pressing the keys; Toggle, Push-to-talk or Hybrid; a shortcut per mode), **Pasting and sounds** (paste or type, clipboard restore, trailing space, auto-switching modes by app, recording indicator, sounds, notifications, theme, start at login), **Microphone** (device and a 5-second test), **Vocabulary** (words to spell exactly, suggestions from your history, replacements), **Speech and Claude** (Whisper model, language, Claude model, login check) |

**Show advanced options**, at the bottom of Settings, reveals the rest: Whisper processor, precision, beam size, silence skipping, transcribe-while-speaking, batched mode, **Install GPU libraries**; Claude CLI path, timeout, subscription-only, fallback, extra CLI arguments; **Speed** (pre-warm, safe mode, Smart Clean length, **Run speed test**); push-to-talk timing; recording limits; your speed numbers; and the data, settings and log files.

The tray menu has just **Start / stop**, **Mode**, **Open Claude Dictate**, **Copy last dictation** and **Quit**.

## Speed

In 2.1 the text appeared about **4 s** after you stopped speaking (median of 22 real dictations), and ~73% of that was the Claude call. Version 2.2 attacks each part of that wait:

| | What it does |
|---|---|
| **Pre-warmed Claude** | Claude Code starts the moment you start recording, so its own start-up happens while you speak. When you stop, only the model call is left. |
| **Safe mode** | The dictation call skips your Claude Code CLAUDE.md, skills, plugins, hooks and MCP servers (`--safe-mode`). It starts faster, uses fewer tokens, and your hooks don't fire on every dictation. Your subscription login works as usual. |
| **Smart Clean** | Whisper already punctuates well: in real use, 4 in 10 dictations came back from Claude unchanged. With Smart Clean (on for the Clean mode), Claude is only called when the transcript has fillers, hesitations, self-corrections, repeated words or more than 300 characters. Otherwise the text is tidied locally. |
| **Transcribe while you speak** | Finished sentences are transcribed during the recording, at natural pauses found by the Silero voice detector. When you stop, only the last sentence is left: on a 32 s test recording, Whisper's wait went from 7.0 s to 0.45 s. |
| **Large v3 Turbo on GPU** | With an NVIDIA card, *Auto* uses Whisper Large v3 Turbo, which is much better with English technical terms spoken in Portuguese. Live transcription hides its extra cost. |
| **Long recordings** | Batched Whisper for audio over 60 s, fewer retries on noise, and auto-stop after 30 s of silence. |

To measure it on your PC, open Settings → Show advanced options → Speed → **Run speed test**, or run `python -m claude_dictate --benchmark`. Every dictation logs a line like `Timing: 1.21s after stop = whisper 0.31s + claude 0.84s (pre-warmed) + paste 0.03s`, and History shows the same breakdown.

## Default shortcuts

| Windows | Mac | Action |
|---|---|---|
| **Ctrl+Space** | **Option+Space** | Start / stop and paste |
| **Esc** (while recording) | **Esc** | Cancel |
| **Ctrl+Alt+Space** | **Option+Shift+Space** | Next mode |
| **Ctrl+Alt+V** | **Control+Option+V** | Paste the last dictation again |
| **Ctrl+Alt+P** | **Control+Option+P** | Improve the selected text with Prompt Master |

While recording, you can also click the floating indicator to stop, or right-click it to cancel. It never takes focus away from the app you're typing in.

## Built-in modes

| Mode | What it does |
|---|---|
| Voice | Raw transcript; no Claude, fastest, fully offline |
| **Clean** *(default)* | Smallest edits: punctuation, capitals, fillers ("tipo assim", "né", "éé"), self-corrections, misheard technical terms. Keeps your own words. **Smart Clean** on: already-clean text skips Claude |
| Super | Context-aware: uses the active app and selected text to format appropriately |
| Message | Chat-style message. Auto-selected in Slack, Teams, WhatsApp, Discord, Telegram |
| Email | Email body with greeting and closing. Auto-selected in Outlook and Thunderbird |
| Edit selection | **Voice command**: select text, press the shortcut, say "make this more formal" or "translate to English", press again, and the selection is replaced |
| Translate to English | Speak any language, get English |
| **Prompt Master** | Turns a rambling request into a sharp, paste-ready prompt for Claude, ChatGPT, Claude Code, Cursor, Midjourney... (see below) |

## Prompt Master

Inspired by the [prompt-master](https://github.com/nidhinjs/prompt-master) Claude skill. It rewrites a request into a prompt an AI tool can act on first time: it removes repetitions, fillers and self-corrections, merges scattered points, puts the goal first and the details in order, and turns vague complaints into concrete instructions. It shapes the prompt for the tool it's going to: the one you name ("pede pro Claude Code..."), or else the app you're typing in. Chat assistants get the goal plus short Context / Requirements / Output / Done when parts. Coding agents get current state, the change, files, limits and a "done when" check. Image generators get their own format. It keeps every detail you gave, never invents requirements, and asks the AI to check anything essential you left out. The prompt stays in your language, and short requests stay short.

Two ways to use it:

- **Dictate**: pick the Prompt Master mode (Home, the tray, or give it its own shortcut in Settings → Mode shortcuts), then speak your request.
- **Improve text you already have**: select it in any app and press **Ctrl+Alt+P** (Mac: **Control+Option+P**). It's rewritten and replaced in place; if Claude fails, your text is left as it was. Settings → Shortcuts → "Improve selected text with" can use another mode instead, e.g. Clean.

It uses Sonnet by default, which writes better prompts than Haiku but takes a few seconds longer. Change it under Modes → Prompt Master → Claude model. To get prompts in English whatever language you speak, add "Always write the prompt in English" to its instructions.

## How it uses your Claude subscription

Claude can't transcribe audio, so speech-to-text runs locally with [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Claude does the rewriting through the official **Claude Code CLI** (`claude -p`), logged in with your claude.ai account. Each formatted dictation counts against your Pro/Max limits; Voice mode uses none. The app strips `ANTHROPIC_API_KEY` from that call so it never bills the API by accident. Each call uses a minimal system prompt, safe mode, no tools, no MCP servers and no saved session, and runs from an empty folder. It's fast and can't touch your files. Older Claude Code versions without `--safe-mode` or stream-json are detected, and the app falls back automatically.

If Claude fails (offline, limit reached), dictation still pastes the raw transcript. Voice-command modes paste nothing instead, so your selection is never replaced by the spoken instruction.

## Where things are stored

Windows: `%APPDATA%\ClaudeDictate\`. Mac: `~/Library/Application Support/ClaudeDictate/`. Inside: `config.json` (all settings), `history.db`, `recordings` (only with "Keep audio"), and `claude_dictate.log`. A v1 `config.json` in the app folder is imported automatically on first start.

## Troubleshooting

- **`cublas64_12.dll` / cuDNN errors**: Settings → Show advanced options → *Install GPU libraries*, then restart. Until then the app falls back to CPU automatically.
- **Shortcut does nothing in some apps**: Windows blocks key events to apps running as Administrator. Run Claude Dictate as admin too, or avoid elevated targets.
- **A shortcut conflicts with another app**: Settings → Shortcuts → Change. Saving warns you about duplicates, and Settings lists any shortcut Windows refused.
- **"Claude CLI exited with 1 … not logged in"**: run `claude` in a terminal and log in, then Settings → *Check Claude login* (Home shows the login status too).
- **Slow**: use Whisper `base`/`small` on CPU, `large-v3-turbo` on GPU, and Claude `haiku`.
- **Mac: the shortcut does nothing**: allow Claude Dictate under System Settings → Privacy & Security → Accessibility (after an update, switch it off and on). Settings → Pasting and sounds shows the status.
- **Mac: "Claude Code CLI not found"**: install it with `curl -fsSL https://claude.ai/install.sh | bash`, run `claude` once to log in, and restart Claude Dictate. It also looks in Homebrew and your shell's PATH.
- **Check an install**: `--self-test` (below) lists every part and whether it loads.
- Logs: Settings → Show advanced options → Files → Log file.

## Command line

```
.venv\Scripts\python -m claude_dictate                    start (or open Settings if running)
.venv\Scripts\python -m claude_dictate --quit             close the running app
.venv\Scripts\python -m claude_dictate --install-shortcuts
.venv\Scripts\python -m claude_dictate --check-claude
.venv\Scripts\python -m claude_dictate --test-mic 5
.venv\Scripts\python -m claude_dictate --list-devices
.venv\Scripts\python -m claude_dictate --benchmark            Claude step: before vs now
.venv\Scripts\python -m claude_dictate --benchmark-audio F    Whisper: whole file vs live chunks
.venv\Scripts\python -m claude_dictate --self-test [WAV]       check the install (and transcribe a file)
```

On a Mac the packaged app takes the same options: `"/Applications/Claude Dictate.app/Contents/MacOS/Claude Dictate" --self-test`.

## Development

You need Windows or macOS and Python 3.10–3.13 (with Tkinter) to run the app. The tests also run on Linux.

```bat
git clone https://github.com/Pablokaer/Claude-dictate.git
cd Claude-dictate
install.bat          :: creates .venv, installs requirements, adds shortcuts, starts the app
run-debug.bat        :: run with a console showing the log
```

On a Mac: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python -m claude_dictate` (allow Terminal under Accessibility when running it this way).

Tests and lint:

```bat
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m pyflakes claude_dictate tests
```

On Linux, run the GUI test under a virtual display: `xvfb-run -a python -m pytest`.

### Building the installer

With [NSIS 3](https://nsis.sourceforge.io/) installed:

```bat
cd installer
makensis setup.nsi                 :: -> "Claude Dictate Setup.exe"
makensis /DVERSION=2.1.0 setup.nsi :: custom version
```

### Building the Mac app

On a Mac with Python 3.10–3.13 (python.org build, with Tkinter): `bash packaging/macos/build.sh`. It installs the requirements and PyInstaller, builds `dist/macos/Claude Dictate.app`, signs it ad hoc and makes `dist/Claude-Dictate-<version>-macOS-<Apple-Silicon|Intel>.dmg` for the Mac it runs on.

### Releases

GitHub Actions runs the tests on Windows, macOS and Linux on every push (`.github/workflows/ci.yml`). Pushing a tag such as `v2.3.0` (it must match `__version__`) runs `release.yml`: it builds the Windows installer, installs it silently and self-tests the installed app; builds the Mac app on Apple silicon and on Intel, self-tests it (including transcribing `tests/data/hello.wav`), starts it and quits it; then publishes one GitHub Release with all three files and the notes from `CHANGELOG.md`. *Actions → Release → Run workflow* does the same without publishing.

## Code layout

```
claude_dictate/
  engine.py            state machine: hotkeys → record → transcribe → Claude → paste (UI-independent)
  live.py              transcribes finished sentences while you speak (pause detection with Silero VAD)
  claude_formatter.py  Claude Code over stream-json: pre-warmed sessions, safe mode, fallbacks, timeouts
  textclean.py         Smart Clean: does this transcript need Claude? local tidy-up when not
  transcriber.py       faster-whisper: auto model, offline-first loading, batched long audio, GPU→CPU fallback
  recorder.py          microphone into a growing 16 kHz buffer, level meter, silence tracking
  hotkeys.py           global shortcuts (toggle / hold / hybrid), capture for Settings
  keys.py              keyboard backend: `keyboard` on Windows, mac_keys.py (Quartz event tap) on macOS
  macos.py             Mac: permissions, front app, login item, sounds, PATH   osinfo.py  platform facts
  selftest.py          --self-test (used by the release workflow on every build)
  context.py           active app, selected text, clipboard     paster.py  paste/type, background clipboard restore
  history.py           SQLite history with per-stage timings    config.py  defaults, modes, migrations
  vocab.py             vocabulary suggestions from history      benchmark.py  speed tests
  shortcuts.py         icon, app ID, Start menu / startup shortcuts   single_instance.py  one copy running
  ui/                  app.py (Tk + tray), settings.py (window), pages/ (one module per page),
                       overlay.py, tray.py, theme.py, widgets.py
installer/             NSIS script (setup.nsi), icon and wizard image
packaging/macos/       PyInstaller spec, build.sh (app + DMG), GUI smoke test, .icns icon
tools/make_icons.py    renders the icons (cairo)       tools/release_notes.py  text of a GitHub Release
tests/                 pytest suite, incl. a fake `claude` CLI speaking stream-json
docs/screenshots/      images used in this README
```

Claude Dictate is not affiliated with Anthropic or superwhisper.
