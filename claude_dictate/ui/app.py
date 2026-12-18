"""Desktop app: Tk main loop + tray + overlay + settings, wired to the Engine."""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
import tkinter as tk

from .. import config as config_mod
from ..engine import LOADING, PROCESSING, RECORDING, Engine
from ..history import History
from ..shortcuts import asset, icon_path
from .. import __version__
from ..single_instance import InstanceServer, clear_running_info, write_running_info
from .overlay import Overlay
from .theme import apply_theme
from .tray import Tray

log = logging.getLogger(__name__)


def _dpi_aware() -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass


class GuiApp:
    def __init__(self, cfg: dict, first_run: bool = False):
        _dpi_aware()
        self.first_run = first_run
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("Claude Dictate")
        if sys.platform == "darwin":
            self._mac_setup()
        else:
            try:
                self.root.iconbitmap(default=str(icon_path()))
            except Exception:  # noqa: BLE001
                pass
        try:  # crisp icon for the taskbar / Alt+Tab at any DPI
            self._icons = [tk.PhotoImage(file=str(asset(n))) for n in ("icon-256.png", "icon-32.png")]
            self.root.iconphoto(True, *self._icons)
        except Exception:  # noqa: BLE001
            pass
        self.palette = apply_theme(self.root, cfg.get("theme", "dark"))
        self.events: queue.Queue = queue.Queue()
        self.model_status = "Loading..."
        self._last_event = time.time()
        self.settings = None

        self.history = History(config_mod.data_dir())
        self.engine = Engine(cfg, self.post, history=self.history)
        self.overlay = Overlay(self.root, self.engine)
        self.overlay.configure(cfg.get("show_overlay", True), cfg.get("overlay_position", "bottom"))
        self.tray = Tray(self)
        self.server = None
        try:
            self.server = InstanceServer(lambda: self.post("show_settings", tab="general"),
                                         lambda: self.post("quit"), self.is_alive)
        except OSError:
            log.warning("Single-instance port busy")

    def _mac_setup(self) -> None:
        """Menu-bar app (no Dock icon, never takes focus on its own); clicking the app again in
        Finder / Launchpad opens Settings, and Quit from the system goes through our own quit."""
        from .. import macos

        macos.make_accessory_app()
        try:
            self.root.createcommand("::tk::mac::ReopenApplication", lambda *_: self.post("show_settings", tab="general"))
            self.root.createcommand("::tk::mac::Quit", lambda *_: self.post("quit"))
        except tk.TclError:
            pass

    def _check_mac_permissions(self) -> None:
        from .. import macos

        if macos.accessibility_trusted(prompt=True) is False:
            self.post("notify", message="Allow Claude Dictate in System Settings > Privacy & Security > "
                                        "Accessibility, so its shortcut and pasting work.")

    def is_alive(self, timeout: float = 3.0) -> bool:
        """True if the Tk thread is still processing events (used when the icon is clicked again)."""
        ev = threading.Event()
        self.post("ping", ev=ev)
        return ev.wait(timeout)

    # events can come from any thread; they are handled on the Tk thread
    def post(self, event: str, **data) -> None:
        self.events.put((event, data))

    def _pump(self) -> None:
        """Handle engine events on the Tk thread. Polls fast while something is happening and
        slowly when idle, so the app costs almost no CPU in the background."""
        handled = False
        try:
            while True:
                event, data = self.events.get_nowait()
                handled = True
                try:
                    self._handle(event, data)
                except Exception:  # noqa: BLE001
                    log.exception("Event %s failed", event)
        except queue.Empty:
            pass
        now = time.time()
        if handled:
            self._last_event = now
        busy = self.engine.state in (RECORDING, PROCESSING, LOADING) or now - self._last_event < 2.0
        self.root.after(30 if busy else 120, self._pump)

    def _handle(self, event: str, data: dict) -> None:
        if event == "ping":
            data["ev"].set()
        elif event == "state":
            self.overlay.update_state(data["state"], data["label"], data.get("stage", ""))
            self.tray.update(data["state"], data["label"], data.get("stage", ""))
            if self.settings:
                self.settings.update_engine_state()
        elif event == "notify":
            self.tray.notify(data["message"])
        elif event == "mode_changed":
            self.tray.refresh_menu()
            if self.settings:
                self.settings.on_mode_changed(data["mode"])
        elif event == "set_mode":
            self.engine.set_mode(data["mode"])
        elif event == "history_added":
            if self.settings and self.settings.current == "history":
                self.settings.refresh_history()
        elif event == "model_status":
            self.model_status = data["text"]
            if self.settings:
                self.settings.on_model_status(data["text"])
        elif event == "show_settings":
            self.open_settings(data.get("tab", "general"))
        elif event == "quit":
            self.quit()

    def open_settings(self, tab: str = "general") -> None:
        from .settings import SettingsWindow

        if sys.platform == "darwin":  # an accessory app has to bring itself forward
            from ..macos import activate_self

            activate_self()
        if self.settings is not None:
            try:
                self.settings.show(tab)
                self.settings.win.deiconify()
                self.settings.win.lift()
                self.settings.win.focus_force()
                return
            except tk.TclError:
                self.settings = None
        self.settings = SettingsWindow(self, tab)

    def reopen_settings(self, tab: str) -> None:
        if self.settings:
            self.settings.destroy()
        self.open_settings(tab)

    def on_config_applied(self) -> None:
        cfg = self.engine.cfg
        self.palette = apply_theme(self.root, cfg.get("theme", "dark"))
        self.overlay.configure(cfg.get("show_overlay", True), cfg.get("overlay_position", "bottom"))
        self.tray.refresh_menu()

    @staticmethod
    def _refresh_branding() -> None:
        """Give the Start menu / Desktop / startup shortcuts the current icon and app ID (once)."""
        try:
            from .. import shortcuts

            shortcuts.refresh_branding()
        except Exception:  # noqa: BLE001
            log.warning("Could not update shortcuts", exc_info=True)

    def quit(self) -> None:
        log.info("Quitting")
        clear_running_info(config_mod.data_dir() / "running.json")
        try:
            self.engine.shutdown()
        finally:
            self.tray.stop()
            if self.server:
                self.server.close()
            self.root.after(50, self.root.destroy)

    def run(self) -> None:
        write_running_info(config_mod.data_dir() / "running.json", __version__)
        log.info("Claude Dictate %s started", __version__)
        if sys.platform == "win32":
            threading.Thread(target=self._refresh_branding, daemon=True).start()
        self.tray.start()
        if sys.platform == "darwin":
            self.root.after(800, self._check_mac_permissions)
        self.engine.start()
        self.root.after(30, self._pump)
        if self.first_run:
            self.root.after(400, lambda: self.open_settings("general"))
        self.root.mainloop()
