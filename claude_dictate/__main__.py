"""Entry point.

  python -m claude_dictate                    start the app and open its window
  python -m claude_dictate --background       start in the tray only (used at Windows sign-in)
  python -m claude_dictate --settings         start (or bring up) the settings window
  python -m claude_dictate --quit             close the running app
  python -m claude_dictate --install-shortcuts   add Start menu (and desktop) shortcuts
  python -m claude_dictate --check-claude     test the Claude step
  python -m claude_dictate --test-mic 5       record 5 s and print the transcript
  python -m claude_dictate --list-devices     list microphones
  python -m claude_dictate --benchmark        speed test of the Claude step (before vs now)
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import sys

from . import config as config_mod

log = logging.getLogger("claude_dictate")


def _setup_logging() -> None:
    log_file = config_mod.data_dir() / "claude_dictate.log"
    handlers: list[logging.Handler] = [
        logging.handlers.RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    ]
    if sys.stderr is not None:  # pythonw has no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=handlers)


def main() -> int:
    # Whisper's model hub: no telemetry, and no progress bars (there is no console under pythonw).
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    parser = argparse.ArgumentParser(prog="claude_dictate")
    parser.add_argument("--settings", action="store_true", help="open the settings window")
    parser.add_argument("--quit", action="store_true", help="close the running app")
    parser.add_argument("--background", action="store_true", help="start in the tray without opening the window")
    parser.add_argument("--install-shortcuts", action="store_true", help="create Start menu + desktop shortcuts")
    parser.add_argument("--no-desktop", action="store_true", help="with --install-shortcuts: Start menu only")
    parser.add_argument("--check-claude", action="store_true", help="send a sample transcript to Claude")
    parser.add_argument("--list-devices", action="store_true", help="list audio input devices")
    parser.add_argument("--test-mic", type=float, metavar="SECONDS", help="record N seconds and print the transcript")
    parser.add_argument("--benchmark", action="store_true", help="time the Claude step: before vs now (9 short requests)")
    parser.add_argument("--benchmark-audio", metavar="FILE", help="time Whisper on a recording: whole vs live chunks")
    parser.add_argument("--self-test", nargs="?", const="", metavar="WAV",
                        help="check this install; with a WAV file, also transcribe it")
    parser.add_argument("--self-test-model", default="tiny", metavar="MODEL", help="Whisper model for --self-test")
    parser.add_argument("--no-gui", action="store_true", help="with --self-test: skip the Tk window check")
    args = parser.parse_args()

    if sys.platform == "darwin":  # opened from Finder: no Homebrew / ~/.local/bin in PATH
        from .macos import fix_path

        fix_path()

    if args.self_test is not None:
        from .selftest import run_self_test

        return run_self_test(args.self_test or None, model=args.self_test_model, gui=not args.no_gui)

    if args.quit:
        from .single_instance import QUIT, kill_other_instances, notify_running_instance

        if notify_running_instance(QUIT) == "ok":
            print("Closed the running app.")
        elif kill_other_instances():
            print("Ended the running app.")
        else:
            print("Claude Dictate is not running.")
        return 0

    _setup_logging()
    _install_excepthooks()
    first_run = not config_mod.config_path().exists() and not (config_mod.PROJECT_DIR / "config.json").exists()
    cfg = config_mod.load_config()
    if first_run:
        config_mod.save_config(cfg)

    if args.install_shortcuts:
        if sys.platform != "win32":
            print("Nothing to do here: on macOS, drag Claude Dictate to Applications.")
            return 0
        from .shortcuts import install_shortcuts

        for path in install_shortcuts(desktop=not args.no_desktop):
            print("Created", path)
        return 0

    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return 0

    if args.benchmark or args.benchmark_audio:
        from . import benchmark

        if args.benchmark_audio:
            benchmark.benchmark_whisper(cfg, args.benchmark_audio)
        if args.benchmark:
            print(benchmark.claude_status_line(cfg))
            benchmark.benchmark_claude(cfg)
        return 0

    if args.check_claude:
        from .claude_formatter import claude_status, format_with_claude

        print(claude_status(cfg))
        sample = "um so tipo eu queria saber se a reunião de amanhã ainda tá de pé né às três da tarde"
        print("\nInput :", sample)
        print("Output:", format_with_claude(sample, cfg["modes"].get("clean", next(iter(cfg["modes"].values())))["prompt"], cfg))
        return 0

    if args.test_mic:
        import time

        from .recorder import Recorder
        from .transcriber import Transcriber

        rec = Recorder(cfg["sample_rate"], cfg.get("input_device"))
        print(f"Recording {args.test_mic:.0f}s... speak now")
        rec.start()
        time.sleep(args.test_mic)
        audio = rec.stop()
        print("Transcribing...")
        print("Text:", Transcriber(cfg, on_fallback=print).transcribe(audio))
        return 0

    import time

    from . import __version__
    from .single_instance import kill_other_instances, notify_running_instance, replace_older_instance

    # An updated install: close the old version still running from memory, then start this one.
    replaced = replace_older_instance(__version__, config_mod.data_dir() / "running.json")
    status = None if replaced in ("none", "replaced", "killed") else notify_running_instance()
    if status == "ok":
        return 0  # the running copy opens its settings window
    if status in ("hung", "stale"):
        log.warning("A running copy is not responding (%s); restarting", status)
        kill_other_instances()
        time.sleep(1.5)

    from .shortcuts import set_process_app_id
    from .ui.app import GuiApp

    set_process_app_id()  # before any window: taskbar/notifications show Claude Dictate, not Python

    # Clicking the icon always shows the window; only the Windows-startup shortcut starts hidden.
    GuiApp(cfg, first_run=not args.background or first_run).run()
    return 0


def _show_error(title: str, message: str) -> None:
    """A visible error even when started from the icon (pythonw has no console)."""
    if sys.platform == "darwin":
        try:
            import subprocess

            def q(s: str) -> str:
                return s.replace("\\", "\\\\").replace('"', '\\"')

            subprocess.run(["osascript", "-e", f'display alert "{q(title)}" message "{q(message)}" as critical'],
                           timeout=600)
            return
        except Exception:  # noqa: BLE001
            pass
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
            return
        except Exception:  # noqa: BLE001
            pass
    print(f"{title}: {message}", file=sys.stderr or sys.__stdout__)


def _install_excepthooks() -> None:
    def hook(exc_type, exc, tb):
        log.critical("Unhandled error", exc_info=(exc_type, exc, tb))

    def thread_hook(args):
        log.critical("Unhandled error in thread %s", getattr(args.thread, "name", "?"),
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = hook
    import threading

    threading.excepthook = thread_hook


def run() -> int:
    try:
        return main()
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001
        log.critical("Claude Dictate crashed", exc_info=True)
        log_file = config_mod.data_dir() / "claude_dictate.log"
        _show_error("Claude Dictate could not start",
                    f"{type(exc).__name__}: {exc}\n\nDetails are in:\n{log_file}")
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
