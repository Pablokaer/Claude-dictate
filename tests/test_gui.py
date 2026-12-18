import os
import sys

import pytest

tk = pytest.importorskip("tkinter")


@pytest.mark.skipif(not os.environ.get("DISPLAY") and sys.platform not in ("win32", "darwin"),
                    reason="needs a display (run under xvfb-run)")
def test_settings_window_builds_every_page(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_DICTATE_HOME", str(tmp_path))
    from claude_dictate import config as config_mod
    from claude_dictate.engine import Engine
    from claude_dictate.history import History
    from claude_dictate.ui.settings import PAGES, SettingsWindow
    from claude_dictate.ui.theme import apply_theme
    from test_engine import FakeCtx, FakeHotkeys, FakeRecorder, FakeTranscriber

    class App:
        pass

    app = App()
    app.root = tk.Tk()
    app.root.withdraw()
    app.palette = apply_theme(app.root, "dark")
    app.model_status = "ready"
    app.settings = None
    cfg = config_mod.load_config()
    app.engine = Engine(cfg, lambda *a, **k: None, recorder=FakeRecorder(), transcriber=FakeTranscriber(),
                        hotkeys=FakeHotkeys(), history=History(tmp_path), ctx=FakeCtx(), persist=False)
    app.engine.state = "idle"
    app.on_config_applied = lambda: None
    app.reopen_settings = lambda t: None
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
    app.root.destroy()
