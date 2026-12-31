"""The Claude Dictate window: Home, Modes, History and Settings.

The window itself (navigation, helpers, save/close) lives here; each page or Settings section is a
mixin in ui/pages/. Settings shows the everyday options; rarely needed ones sit under
"Show advanced options".
"""

from __future__ import annotations

import copy
import json
import logging
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable

from .. import __version__
from .. import config as config_mod
from .. import shortcuts
from ..hotkeys import normalize, pretty
from .pages.about import AboutPage
from .pages.common import GLOBAL_HOTKEYS, PAGES, TAB_ALIASES
from .pages.general import GeneralPage
from .pages.history import HistoryPage
from .pages.home import HomePage
from .pages.microphone import MicrophonePage
from .pages.models import ModelsPage
from .pages.modes import ModesPage
from .pages.vocabulary import VocabularyPage
from .theme import style_text
from .widgets import ScrollableFrame

log = logging.getLogger(__name__)


class SettingsWindow(HomePage, GeneralPage, ModesPage, ModelsPage, VocabularyPage, MicrophonePage, HistoryPage,
                     AboutPage):
    def __init__(self, app, tab: str = "home"):
        self.app = app
        self.engine = app.engine
        self.p = app.palette
        self.cfg = self.engine.snapshot_config()
        self.vars: dict[str, tk.Variable] = {}
        self.pages: dict[str, ttk.Frame] = {}
        self.current = None
        self.mode_key: str | None = None

        self.win = tk.Toplevel(app.root)
        self.win.title("Claude Dictate")
        if sys.platform == "darwin":  # larger type on macOS (see theme.FONT_SCALE)
            self.win.geometry("1180x800")
            self.win.minsize(1000, 660)
        else:
            self.win.geometry("1060x740")
            self.win.minsize(920, 620)
        self.win.configure(background=self.p["bg"])
        try:
            self.win.iconbitmap(str(shortcuts.icon_path()))
        except Exception:  # noqa: BLE001
            pass
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        side = ttk.Frame(self.win, style="Side.TFrame", width=236)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        try:
            self._brand_img = tk.PhotoImage(file=str(shortcuts.asset("icon-32.png")))
        except tk.TclError:
            self._brand_img = None
        ttk.Label(side, text=" Claude Dictate", style="Brand.TLabel", image=self._brand_img or "",
                  compound="left").pack(anchor="w", padx=16, pady=(20, 0))
        self.side_status = ttk.Label(side, text="", style="SideMuted.TLabel")
        self.side_status.pack(anchor="w", padx=24, pady=(2, 16))
        self.nav_var = tk.StringVar(value=TAB_ALIASES.get(tab, tab))
        for key, label, _ in PAGES:
            ttk.Radiobutton(side, text=label, value=key, variable=self.nav_var, style="Nav.TRadiobutton",
                            command=lambda k=key: self.show(k)).pack(fill="x", padx=10, pady=1)
        ttk.Label(side, text=f"v{__version__}", style="SideMuted.TLabel").pack(side="bottom", anchor="w", padx=24, pady=14)

        main = ttk.Frame(self.win)
        main.pack(side="left", fill="both", expand=True)
        head = ttk.Frame(main, padding=(26, 20, 26, 0))
        head.pack(fill="x")
        self.title_lbl = ttk.Label(head, text="", style="Title.TLabel")
        self.title_lbl.pack(anchor="w")
        self.sub_lbl = ttk.Label(head, text="", style="Muted.TLabel")
        self.sub_lbl.pack(anchor="w")
        self.content = ttk.Frame(main)
        self.content.pack(fill="both", expand=True)
        ttk.Separator(main).pack(fill="x")
        foot = ttk.Frame(main, padding=(26, 10))
        foot.pack(fill="x")
        self.status = ttk.Label(foot, text="", style="Status.TLabel")
        self.status.pack(side="left")
        ttk.Button(foot, text="Save", command=self.save, width=10).pack(side="right")
        ttk.Button(foot, text="Close", style="Ghost.TButton", command=self.close, width=10).pack(side="right", padx=8)

        self.update_engine_state()
        self.show(tab)
        self.win.lift()
        self.win.focus_force()

    # ================================================================== infrastructure
    def show(self, key: str) -> None:
        open_file = key == "file"
        key = TAB_ALIASES.get(key, key)
        if key not in {k for k, _, _ in PAGES}:
            key = "home"
        if self.current == "modes":
            self._commit_mode_form()
        self.nav_var.set(key)
        for k, label, sub in PAGES:
            if k == key:
                self.title_lbl.configure(text=label)
                self.sub_lbl.configure(text=sub)
        if self.current and self.current in self.pages:
            self.pages[self.current].pack_forget()
        if key == "settings" and key in self.pages and self._settings_sig != self._modes_sig():
            self._commit_vocab()  # modes were renamed or added: rebuild the mode shortcut list
            self.pages.pop(key).destroy()
        if key == "home" and key in self.pages:  # shortcuts and modes may have changed meanwhile
            self.pages.pop(key).destroy()
        if key not in self.pages:
            self.pages[key] = getattr(self, f"_build_{key}")()
        self.pages[key].pack(fill="both", expand=True)
        self.current = key
        if key == "history":
            self.refresh_history()
            if open_file:
                self.open_file_dialog()

    # ================================================================== Settings page
    def _modes_sig(self) -> str:
        return json.dumps([(k, m.get("label"), m.get("hotkey"), m.get("use_claude"), m.get("kind"))
                           for k, m in self.cfg["modes"].items()])

    def _build_settings(self):
        page, b = self._scroll_page()
        self.settings_scroll = page
        self._settings_sig = self._modes_sig()
        self._sec_shortcuts(b)
        self._sec_pasting(b)
        self._sec_microphone(b)
        self._sec_vocabulary(b)
        self._sec_models(b)
        show = tk.BooleanVar(value=bool(getattr(self.app, "show_advanced", False)))
        self.vars["show_advanced"] = show
        ttk.Checkbutton(b, text="Show advanced options", variable=show, style="Plain.TCheckbutton",
                        command=lambda: self._toggle_advanced(show.get())).pack(anchor="w", pady=(4, 8))
        self.advanced = ttk.Frame(b)
        self._sec_models_advanced(self.advanced)
        self._sec_shortcuts_advanced(self.advanced)
        self._sec_microphone_advanced(self.advanced)
        self._sec_diagnostics(self.advanced)
        if show.get():
            self.advanced.pack(fill="x")
        return page

    def _toggle_advanced(self, on: bool) -> None:
        self.app.show_advanced = on  # remembered while the app runs
        if on:
            self.advanced.pack(fill="x")
        else:
            self.advanced.pack_forget()

    def _scroll_to(self, widget) -> None:
        sf = getattr(self, "settings_scroll", None)
        if sf is None or not widget.winfo_exists():
            return
        self.win.update_idletasks()
        height = max(1, sf.body.winfo_height())
        sf.canvas.yview_moveto(max(0.0, (widget.winfo_rooty() - sf.body.winfo_rooty() - 12) / height))

    def test_microphone(self) -> None:
        """From Home: open Settings at the Microphone section and start the 5-second test."""
        self.show("settings")
        self._scroll_to(self.mic_section)
        self._test_mic()

    @staticmethod
    def app_font() -> str:
        from .theme import ui_font_family

        return ui_font_family()

    def set_status(self, text: str, error: bool = False) -> None:
        self.status.configure(text=text, foreground=self.p["danger"] if error else self.p["muted"])

    def _scroll_page(self) -> tuple[ttk.Frame, ttk.Frame]:
        sf = ScrollableFrame(self.content)
        sf.set_bg(self.p["bg"])
        return sf, sf.body

    def _bind(self, key: str, var: tk.Variable, conv: Callable = lambda v: v, target: dict | None = None) -> tk.Variable:
        target = self.cfg if target is None else target

        def write(*_):
            try:
                target[key] = conv(var.get())
            except (ValueError, tk.TclError):
                pass

        var.trace_add("write", write)
        self.vars[f"{id(target)}:{key}"] = var
        return var

    def check(self, parent, key: str, text: str, target: dict | None = None, style: str = "TCheckbutton"):
        target = self.cfg if target is None else target
        var = self._bind(key, tk.BooleanVar(value=bool(target.get(key))), bool, target)
        cb = ttk.Checkbutton(parent, text=text, variable=var, style=style)
        cb.pack(anchor="w", pady=3)
        return cb

    def spin(self, parent, key: str, lo, hi, inc=1, width=8, conv=int):
        var = self._bind(key, tk.StringVar(value=str(self.cfg.get(key))), conv)
        sb = ttk.Spinbox(parent, from_=lo, to=hi, increment=inc, textvariable=var, width=width)
        sb.pack(side="left")
        return sb

    def combo(self, parent, choices: list[tuple[Any, str]], current, on_select: Callable[[Any], None], width=28):
        labels = [lbl for _, lbl in choices]
        values = [v for v, _ in choices]
        cb = ttk.Combobox(parent, values=labels, state="readonly", width=width)
        cb.set(labels[values.index(current)] if current in values else labels[0])
        cb.bind("<<ComboboxSelected>>", lambda e: on_select(values[labels.index(cb.get())]))
        cb.pack(side="left")
        return cb

    def _bg(self, fn: Callable[[], Any], done: Callable[[Any], None], fail: Callable[[Exception], None] | None = None):
        """Run fn in a thread; deliver the result on the Tk thread."""

        def worker():
            try:
                res = fn()
                self.app.root.after(0, lambda: done(res))
            except Exception as exc:  # noqa: BLE001
                log.exception("Background task failed")
                self.app.root.after(0, lambda e=exc: (fail or (lambda x: self.set_status(f"Error: {x}", True)))(e))

        threading.Thread(target=worker, daemon=True).start()

    def text_box(self, parent, height=6, value: str = "") -> tk.Text:
        t = tk.Text(parent, height=height)
        style_text(t, self.p)
        t.insert("1.0", value)
        t.pack(fill="x", pady=(4, 2))
        return t

    def update_engine_state(self) -> None:
        if not self.win.winfo_exists():
            return
        e = self.engine
        self.side_status.configure(text=f"{e.state.capitalize()}  ·  {e.mode_spec()['label']}")
        self.home_on_state()

    def on_mode_changed(self, mode: str) -> None:
        self.cfg["mode"] = mode
        self.update_engine_state()
        self.home_on_mode(mode)
        if self.current == "modes":
            self._refresh_mode_list()

    def on_model_status(self, text: str) -> None:
        ModelsPage.on_model_status(self, text)
        self.home_on_model_status(text)

    def on_history_added(self) -> None:
        if self.current == "history":
            self.refresh_history()
        self.home_on_history()

    # ================================================================== save / close
    def _collect(self) -> dict[str, Any] | None:
        if self.current == "modes":
            self._commit_mode_form()
        self._commit_vocab()
        if "extra_args" in self.vars:
            try:
                args = json.loads(self.vars["extra_args"].get() or "[]")
                if not isinstance(args, list):
                    raise ValueError
                self.cfg["claude_extra_args"] = [str(a) for a in args]
            except ValueError:
                messagebox.showerror("Claude Dictate", 'Extra CLI arguments must be a JSON list, e.g. ["--strict-mcp-config"]',
                                     parent=self.win)
                return None
        # duplicate shortcut check
        seen: dict[str, str] = {}
        pairs = [(lbl, self.cfg.get(k)) for k, lbl, _, _ in GLOBAL_HOTKEYS]
        pairs += [(f"Mode '{m['label']}'", m.get("hotkey")) for m in self.cfg["modes"].values()]
        for label, hk in pairs:
            hk = normalize(hk)
            if not hk:
                continue
            if hk in seen:
                messagebox.showerror("Claude Dictate", f"{pretty(hk)} is used by both {seen[hk]} and {label}.",
                                     parent=self.win)
                return None
            seen[hk] = label
        if not normalize(self.cfg.get("hotkey_toggle")) and not any(m.get("hotkey") for m in self.cfg["modes"].values()):
            messagebox.showerror("Claude Dictate", "Set a dictation shortcut, or a shortcut on at least one mode.",
                                 parent=self.win)
            return None
        return self.cfg

    def is_dirty(self) -> bool:
        if self.current == "modes":
            self._commit_mode_form()
        self._commit_vocab()
        a, b = copy.deepcopy(self.cfg), self.engine.snapshot_config()
        for d in (a, b):
            d.pop("launch_at_startup", None)
        return a != b or ("startup" in self.vars and self.vars["startup"].get() != (
            shortcuts.is_launch_at_startup() if sys.platform in ("win32", "darwin") else self.engine.cfg.get("launch_at_startup")))

    def save(self) -> bool:
        cfg = self._collect()
        if cfg is None:
            return False
        if sys.platform in ("win32", "darwin") and "startup" in self.vars:
            try:
                shortcuts.set_launch_at_startup(bool(self.vars["startup"].get()))
            except Exception as exc:  # noqa: BLE001
                self.set_status(f"Could not change startup setting: {exc}", True)
        theme_changed = cfg.get("theme") != self.engine.cfg.get("theme")
        config_mod.save_config(cfg)
        self.engine.apply_config(copy.deepcopy(cfg))
        self.app.on_config_applied()
        if self.engine.hotkey_errors:
            self.set_status("Saved, but some shortcuts failed: " + "; ".join(self.engine.hotkey_errors.values()), True)
        else:
            self.set_status(f"Saved at {time.strftime('%H:%M:%S')}")
        if theme_changed:
            page = self.current
            self.win.after(10, lambda: self.app.reopen_settings(page))
        return True

    def close(self) -> None:
        try:
            dirty = self.is_dirty()
        except Exception:  # noqa: BLE001
            dirty = False
        if dirty:
            ans = messagebox.askyesnocancel("Claude Dictate", "Save your changes before closing?", parent=self.win)
            if ans is None:
                return
            if ans and not self.save():
                return
        self.destroy()

    def destroy(self) -> None:
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        self.app.settings = None
