"""Floating recording indicator (like superwhisper's mini window). Never takes keyboard focus."""

from __future__ import annotations

import math
import sys
import time
import tkinter as tk

from ..engine import PROCESSING, RECORDING
from .theme import font_size, ui_font_family

# transparent colour for the rounded corners (macOS has a real transparent background)
KEY = "systemTransparent" if sys.platform == "darwin" else "#010203"
W, H = 330, 58


def _round_rect(c: tk.Canvas, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


class Overlay:
    def __init__(self, root: tk.Tk, engine):
        self.engine = engine
        self.enabled = True
        self.position = "bottom"
        self.visible = False
        self.state = ""
        self.stage = ""
        self.label = ""
        self.started = 0.0
        self._phase = 0.0
        self._ticking = False

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        if not self._mac_style():
            self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        if sys.platform == "win32":
            self.win.attributes("-transparentcolor", KEY)
        elif sys.platform == "darwin":
            try:
                self.win.attributes("-transparent", True)
            except tk.TclError:
                pass
        self.win.configure(background=KEY)
        self.canvas = tk.Canvas(self.win, width=W, height=H, background=KEY, highlightthickness=0, borderwidth=0)
        self.canvas.pack()
        self.canvas.bind("<Button-1>", lambda e: engine.toggle())
        self.canvas.bind("<Button-3>", lambda e: engine.cancel())
        if sys.platform == "darwin":  # right click is Button-2 on macOS Tk
            self.canvas.bind("<Button-2>", lambda e: engine.cancel())
            self.canvas.bind("<Control-Button-1>", lambda e: engine.cancel())
        fam = ui_font_family()
        self.font_main = (fam, font_size(11), "bold")
        self.font_sub = (fam, font_size(9))

        self.win.geometry(f"{W}x{H}+-2000+-2000")
        self.win.attributes("-alpha", 0.0)
        self.win.deiconify()
        self.win.update_idletasks()
        self._no_activate()

    def _mac_style(self) -> bool:
        """macOS: a floating 'help' window that never activates the app, so clicks and showing it
        don't take focus from the app you're dictating into. Must be set before it is mapped."""
        if sys.platform != "darwin":
            return False
        try:
            self.win.tk.call("::tk::unsupported::MacWindowStyle", "style", self.win._w, "help", "noActivates")
            return True
        except tk.TclError:
            return False

    def _no_activate(self) -> None:
        """WS_EX_NOACTIVATE + TOOLWINDOW: clicks don't steal focus from the app you're dictating into."""
        if sys.platform != "win32":
            return
        try:
            import ctypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.win.winfo_id())
            GWL_EXSTYLE = -20
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | 0x08000000 | 0x00000080 | 0x00000008)
        except Exception:  # noqa: BLE001
            pass

    def configure(self, enabled: bool, position: str) -> None:
        self.enabled, self.position = enabled, position
        if not enabled:
            self._hide()

    def update_state(self, state: str, label: str, stage: str) -> None:
        if state == RECORDING and self.state != RECORDING:
            self.started = time.time()
        self.state, self.label, self.stage = state, label, stage
        if self.enabled and state in (RECORDING, PROCESSING):
            self._show()
        else:
            self._hide()

    def _show(self) -> None:
        if self.visible:
            return
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        x = (sw - W) // 2
        y = 40 if self.position == "top" else sh - H - 90
        self.win.geometry(f"{W}x{H}+{x}+{y}")
        self.win.attributes("-alpha", 0.96)
        self.win.lift()
        self.visible = True
        if not self._ticking:  # the animation only runs while the pill is on screen
            self._ticking = True
            self._tick()

    def _hide(self) -> None:
        if not self.visible:
            return
        self.win.attributes("-alpha", 0.0)
        self.win.geometry(f"{W}x{H}+-2000+-2000")
        self.visible = False

    def _tick(self) -> None:
        if not self.visible:
            self._ticking = False
            return
        self._draw()
        self.win.after(50, self._tick)

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        _round_rect(c, 2, 2, W - 2, H - 2, 26, fill="#18181c", outline="#34343c", width=1)
        self._phase += 0.25
        if self.state == RECORDING:
            pulse = 0.5 + 0.5 * abs(((self._phase * 0.4) % 2) - 1)
            r = 6 + 2 * pulse
            c.create_oval(26 - r, 29 - r, 26 + r, 29 + r, fill="#e0433f", outline="")
            secs = int(time.time() - self.started)
            c.create_text(46, 21, text="Listening", anchor="w", fill="#f2f2f5", font=self.font_main)
            c.create_text(46, 39, text=f"{self.label}  ·  {secs // 60}:{secs % 60:02d}", anchor="w",
                          fill="#a0a0ac", font=self.font_sub)
            level = getattr(self.engine.recorder, "level", 0.0)
            bars = 14
            for i in range(bars):
                h = 4 + 30 * level * (0.45 + 0.55 * abs(((i * 37 + self._phase * 9) % 20) / 10 - 1))
                x = W - 24 - (bars - i) * 8
                c.create_rectangle(x, 29 - h / 2, x + 4, 29 + h / 2, fill="#d97757", outline="")
        else:
            # spinner
            for i in range(8):
                ang = (self._phase * 2 + i) % 8
                shade = 70 + int(185 * (i / 7))
                col = f"#{shade:02x}{int(shade * 0.62):02x}{int(shade * 0.5):02x}"

                a = ang * math.pi / 4
                c.create_oval(26 + 9 * math.cos(a) - 2, 29 + 9 * math.sin(a) - 2,
                              26 + 9 * math.cos(a) + 2, 29 + 9 * math.sin(a) + 2, fill=col, outline="")
            stage = {"Transcribing": "Transcribing...", "Claude": "Claude is formatting...",
                     "Pasting": "Pasting..."}.get(self.stage, "Working...")
            c.create_text(46, 21, text=stage, anchor="w", fill="#f2f2f5", font=self.font_main)
            c.create_text(46, 39, text=self.label, anchor="w", fill="#a0a0ac", font=self.font_sub)
        if self.state == RECORDING:
            c.create_text(W - 22, 52, text="click = stop · right-click = cancel", anchor="e",
                          fill="#5d5d68", font=(self.font_sub[0], font_size(7)))
