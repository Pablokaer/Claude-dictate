import os
import sys

import pytest

tk = pytest.importorskip("tkinter")


needs_display = pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform not in ("win32", "darwin"),
                                   reason="needs a display (run under xvfb-run)")


@pytest.fixture(scope="module")
def tk_root():
    """One Tk for all GUI tests: a second Tk() in the same process sometimes fails to find tk.tcl
    on GitHub's Windows Python 3.13."""
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


def _window(tmp_path, monkeypatch, root):
    monkeypatch.setenv("CLAUDE_DICTATE_HOME", str(tmp_path))
    from claude_dictate import config as config_mod
    from claude_dictate.engine import Engine
    from claude_dictate.history import History
    from claude_dictate.ui.theme import apply_theme
    from test_engine import FakeCtx, FakeHotkeys, FakeRecorder, FakeTranscriber

    class App:
        pass

    app = App()
    app.root = root
    app.palette = apply_theme(app.root, "dark")
    app.model_status = "ready"
    app.settings = None
    app.claude_summary = ("Claude Code: logged in", True)  # don't run the real CLI in tests
    cfg = config_mod.load_config()
    app.engine = Engine(cfg, lambda *a, **k: None, recorder=FakeRecorder(), transcriber=FakeTranscriber(),
                        hotkeys=FakeHotkeys(), history=History(tmp_path), ctx=FakeCtx(), persist=False)
    app.engine.state = "idle"
    app.on_config_applied = lambda: None
    app.reopen_settings = lambda t: None
    return app, config_mod


@needs_display
def test_settings_window_builds_every_page(tmp_path, monkeypatch, tk_root):
    from claude_dictate.ui.settings import PAGES, SettingsWindow

    app, config_mod = _window(tmp_path, monkeypatch, tk_root)
    sw = SettingsWindow(app, "general")
    for key, *_ in PAGES:
        sw.show(key)
        app.root.update()
    # edit a mode, add one, then save: config round-trips through the engine
    sw.show("modes")
    sw.mode_form["label"].set("Clean renamed")
    sw._mode_add()
    sw.cfg["hotkey_toggle"] = "f9"
    assert sw.save()
    saved = config_mod.load_config()
    assert saved["hotkey_toggle"] == "f9"
    assert saved["modes"]["clean"]["label"] == "Clean renamed"
    assert "custom" in saved["modes"]
    assert app.engine.cfg["hotkey_toggle"] == "f9"
    # duplicate shortcut is refused
    sw.cfg["hotkey_paste_last"] = "f9"
    monkeypatch.setattr("tkinter.messagebox.showerror", lambda *a, **k: None)
    assert not sw.save()
    sw.destroy()


@needs_display
def test_four_pages_old_names_and_advanced_options(tmp_path, monkeypatch, tk_root):
    from claude_dictate.ui.settings import PAGES, SettingsWindow

    app, _ = _window(tmp_path, monkeypatch, tk_root)
    assert [k for k, *_ in PAGES] == ["home", "modes", "history", "settings"]
    sw = SettingsWindow(app, "general")  # names from before 2.5 still work
    assert sw.current == "home"
    for old, new in (("shortcuts", "settings"), ("models", "settings"), ("audio", "settings"),
                     ("vocabulary", "settings"), ("about", "home"), ("general", "home")):
        sw.show(old)
        app.root.update()
        assert sw.current == new
    sw.show("file")  # the tray's old "Transcribe a file": History plus the file window
    app.root.update()
    assert sw.current == "history" and sw.file_win.winfo_exists()
    first = sw.file_win
    sw.open_file_dialog()  # a second click brings back the same window
    assert sw.file_win is first

    sw.show("settings")
    app.root.update()
    assert not sw.advanced.winfo_ismapped()
    sw.vars["show_advanced"].set(True)
    sw._toggle_advanced(True)
    app.root.update()
    assert sw.advanced.winfo_ismapped() and app.show_advanced is True
    sw.destroy()
    sw = SettingsWindow(app, "settings")  # remembered while the app runs
    app.root.update()
    assert sw.advanced.winfo_ismapped()

    sw.show("home")
    app.root.update()
    sw._home_set_mode("prompt")
    assert app.engine.cfg["mode"] == "prompt"
    sw.on_mode_changed("prompt")
    assert sw.home_mode_var.get() == "prompt"
    sw.destroy()


def test_claude_summary_line():
    from claude_dictate.ui.pages.home import claude_summary

    assert claude_summary("CLI: claude\nVersion: 2.1\nAccount: Logged in as pablo@example.com") == (
        "Claude Code: Logged in as pablo@example.com", True)
    text, ok = claude_summary("CLI: claude\nVersion: 2.1\nAccount: Not logged in. Run claude login")
    assert not ok and "not logged in" in text
    assert claude_summary("Claude Code CLI not found. Install it...")[1] is False
