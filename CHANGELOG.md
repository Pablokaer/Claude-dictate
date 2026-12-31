# Changelog

## 2.5.0 - A simpler window
- 4 pages instead of 9: **Home**, Modes, History and Settings. Nothing was removed.
  - **Home** opens first: status (ready, Whisper model, Claude login), mode picker, your shortcuts, the last 5
    dictations with Copy, and Transcribe a file / Test microphone.
  - **Settings** is one page (shortcuts, pasting and sounds, microphone, vocabulary, speech and Claude). Rarely
    needed options sit under **Show advanced options** (remembered while the app runs).
  - **Transcribe a file** opens its own window from History or Home. About's speed numbers and files moved to
    the advanced options.
- Tray menu: Start / stop, Mode, Open Claude Dictate, Copy last dictation, Quit.
- Removed the "Add to Start menu / Desktop" buttons: the installer creates the shortcuts and the app keeps them
  up to date.

## 2.4.0 - Prompt Master
- **Prompt Master mode** (replaces "AI prompt"): turns a rambling request into a sharp, paste-ready prompt.
  It removes repetitions and self-corrections, reorganises the points (goal first), makes vague asks concrete,
  and shapes the prompt for the target: chat assistants, coding agents (Claude Code, Cursor, Copilot...) or
  image generators, named by you or taken from the active app. Never invents details; keeps your language.
  Inspired by the prompt-master Claude skill. Uses Sonnet by default.
- **Improve selected text** (Ctrl+Alt+P, Mac Control+Option+P): select text in any app and it's rewritten
  with Prompt Master (or another mode you pick) and replaced. If Claude fails, the text is left untouched.
- An unchanged "AI prompt" mode is upgraded automatically; a customised one is kept.

## 2.3.0 - macOS
- **Mac version (beta)**: a menu-bar app for Apple silicon and Intel Macs, packaged as a DMG.
  - Global shortcuts and pasting through a native Quartz event tap (no root or sudo needed);
    Option+Space by default, since Ctrl+Space switches the keyboard language on macOS. Right Option and
    other single keys work as push-to-talk.
  - Pastes with Cmd+V into the app you were in, and gives focus back to it if needed.
  - Active-app detection for automatic modes (Mail, Outlook, Slack, Teams, WhatsApp, Messages...).
  - Asks for Accessibility; Settings > General shows the Accessibility status and links to the Microphone setting.
  - Start at login (LaunchAgent), Mac sounds, larger type, a transparent recording indicator that never takes focus.
  - Finds Claude Code in ~/.local/bin, Homebrew or your shell's PATH even when opened from Finder.
- `--self-test [WAV]`: checks every part of an install and can transcribe a sample file.
- Releases: one tag builds and tests the Windows installer (silent install + self-test) and the Mac apps
  (self-test, transcription, start and quit), then publishes them together.
- Fix: "Transcribe a file" failed with PyAV 19 (faster-whisper still passes an option PyAV removed); PyAV is
  pinned below 19.
- Settings: GUI tests now also run on Windows and macOS.

## 2.2.1
- Starting the app after an update closes the older copy still running in the tray and starts the new one.
- Faster start on Windows: with no copy running, the start-up check waited for a connection timeout, took
  that as a frozen copy and ran a PowerShell clean-up (about 2 s, plus a false "not responding" warning).
- Installer builds with the Windows NSIS (paths used forward slashes); CI test fixes.

## 2.2.0 - faster replies
Measured on 22 real dictations before this release, the wait after stopping was ~4.2 s, ~73% of it the Claude call.
- Claude Code starts while you are still speaking (stream-json session, pre-warmed at recording start).
- `--safe-mode` for the dictation call: skips your CLAUDE.md, skills, plugins, hooks and MCP; automatic
  fallback for Claude Code versions without it (or without stream-json).
- Smart Clean: skips Claude when the transcript is already clean (on for Clean), local tidy-up instead.
- Transcribe while speaking: finished sentences are transcribed at pauses (Silero VAD); only the tail is left.
- Whisper model "auto": Large v3 Turbo on an NVIDIA GPU, Small on CPU; loads from the local cache without
  contacting the model hub; batched transcription for audio over 60 s; fewer retries on noise.
- Auto-stop after 30 s of silence; silence level setting; mic test shows voice vs background level.
- Clean prompt rewritten for minimal edits (with examples); old default prompt upgraded automatically.
- Clipboard restored in the background after pasting.
- Per-stage timings in the log, History and About; `--benchmark` and a "Run speed test" button.
- Vocabulary suggestions from history.
- Lower idle CPU (indicator animates only when visible, slower event polling when idle).
- Settings window split into one module per page.

## 2.1.0
- New app icon (vector-rendered, sharp from 16 to 256 px) and matching tray icons per state.
- Windows shows "Claude Dictate" and its icon in the taskbar and notifications instead of "Python"
  (AppUserModelID on the process and on the Start menu / Desktop / startup shortcuts).
- Shortcuts are refreshed automatically the first time the new version starts.
- Logs how long each Claude call took.

## 2.0.1
- Fix: the app could freeze forever when Claude Code was installed through npm (`claude.cmd`):
  Claude is now launched directly and the whole process tree is killed on timeout.
- Clicking the icon always opens the window; a frozen or older running copy is detected and restarted.
- Startup errors are shown in a message box instead of failing silently.
- A dictation can no longer stay stuck in "processing".
- Windows installer (`Claude Dictate Setup.exe`) built with NSIS.

## 2.0.0
- Settings window: shortcuts, modes, models, vocabulary, microphone, history, file transcription.
- Toggle / push-to-talk / hybrid recording, per-mode shortcuts, auto mode by app.
- Context-aware "Super" mode and "Edit selection" voice commands.
- Floating recording indicator, history with re-processing, Start menu / startup shortcuts.

## 1.1
- Fall back to CPU when CUDA libraries (`cublas64_12.dll`, cuDNN) are missing.

## 1.0
- Ctrl+Space dictation: local Whisper transcription, Claude clean-up, paste at the cursor.
