"""System tray icon (pystray, detached so Tk keeps the main thread)."""

from __future__ import annotations

import logging
import sys

from ..hotkeys import pretty
from ..shortcuts import make_icon_image

log = logging.getLogger(__name__)


class Tray:
    def __init__(self, app):
        self.app = app
        self.icon = None
        self.state = "loading"
        self._images = {}

    def _image(self, state: str):
        if state not in self._images:
            self._images[state] = make_icon_image(state, 32)
        return self._images[state]

    def _menu(self):
        import pystray

        app = self.app
        eng = app.engine

        def mode_items():
            for key, spec in eng.cfg["modes"].items():
                yield pystray.MenuItem(
                    spec["label"], (lambda k: lambda *_: app.post("set_mode", mode=k))(key),
                    checked=(lambda k: lambda _i: eng.cfg["mode"] == k)(key), radio=True,
                )

        def copy_last(*_):  # the tray takes the focus, so copy rather than paste
            from ..paster import copy_to_clipboard

            if eng.last_text:
                copy_to_clipboard(eng.last_text)
                app.post("notify", message="Last dictation copied")
            else:
                app.post("notify", message="Nothing dictated yet")

        return pystray.Menu(
            pystray.MenuItem(lambda _i: f"Start / stop  ({pretty(eng.cfg['hotkey_toggle'])})",
                             lambda *_: eng.toggle()),
            pystray.MenuItem("Mode", pystray.Menu(lambda: mode_items())),
            pystray.MenuItem("Open Claude Dictate", lambda *_: app.post("show_settings", tab="home"), default=True),
            pystray.MenuItem("Copy last dictation", copy_last),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda *_: app.post("quit")),
        )

    def start(self) -> None:
        import pystray

        self.icon = pystray.Icon("claude-dictate", self._image("loading"), "Claude Dictate", self._menu())
        self.icon.run_detached()

    def update(self, state: str, label: str, stage: str = "") -> None:
        self.state = state + (f" ({stage})" if stage else "")
        if self.icon is None:
            return
        try:
            self.icon.icon = self._image(state)
            self.icon.title = f"Claude Dictate - {self.state} - {label}"[:127]
            self.icon.update_menu()
        except Exception:  # noqa: BLE001
            log.debug("tray update failed", exc_info=True)

    def refresh_menu(self) -> None:
        if self.icon is not None:
            try:
                self.icon.update_menu()
            except Exception:  # noqa: BLE001
                pass

    def notify(self, message: str) -> None:
        if self.icon is None:
            return
        try:
            self.icon.notify(message[:250], "Claude Dictate")
        except Exception:  # noqa: BLE001
            log.debug("notify failed", exc_info=True)

    def stop(self) -> None:
        if self.icon is not None:
            try:
                if sys.platform == "darwin":  # stop() would also stop the shared Cocoa app Tk runs in
                    self.icon.visible = False
                    return
                self.icon.stop()
            except Exception:  # noqa: BLE001
                pass
