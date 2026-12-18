"""Small reusable Tk widgets."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk
from typing import Callable

from ..hotkeys import normalize, pretty


class ScrollableFrame(ttk.Frame):
    """A vertically scrollable container; put children in `.body`."""

    _wheel_bound = False

    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.body = ttk.Frame(self.canvas, padding=(24, 18, 24, 24))
        self._win = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vbar.pack(side="right", fill="y")
        self.body.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        if not ScrollableFrame._wheel_bound:
            self.bind_all("<MouseWheel>", ScrollableFrame._dispatch_wheel, add="+")
            self.bind_all("<Button-4>", ScrollableFrame._dispatch_wheel, add="+")
            self.bind_all("<Button-5>", ScrollableFrame._dispatch_wheel, add="+")
            ScrollableFrame._wheel_bound = True

    @staticmethod
    def _dispatch_wheel(event):
        """Scroll whichever ScrollableFrame is under the mouse pointer."""
        try:
            w = event.widget.winfo_containing(event.x_root, event.y_root)
        except Exception:  # noqa: BLE001
            return
        while w is not None:
            if isinstance(w, tk.Text) or isinstance(w, tk.Listbox) or isinstance(w, ttk.Treeview):
                return  # these scroll themselves
            if isinstance(w, ScrollableFrame):
                w._wheel(event)
                return
            w = getattr(w, "master", None)

    def set_bg(self, color: str) -> None:
        self.canvas.configure(background=color)

    def _wheel(self, event):
        if self.body.winfo_height() <= self.canvas.winfo_height():
            return
        if getattr(event, "num", None) in (4, 5):
            step = -1 if event.num == 4 else 1
        else:
            step = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
        self.canvas.yview_scroll(step * 3, "units")


def _auto_wrap(label: ttk.Label, container: tk.Misc, margin: int = 0) -> None:
    """Re-wrap a label to whatever width its container actually gets."""
    container.bind("<Configure>", lambda e: label.configure(wraplength=max(120, e.width - margin)), add="+")


def section(parent, title: str, subtitle: str = "") -> ttk.Frame:
    ttk.Label(parent, text=title, style="Section.TLabel").pack(anchor="w", pady=(14, 2))
    if subtitle:
        sub = ttk.Label(parent, text=subtitle, style="Muted.TLabel", wraplength=600, justify="left")
        sub.pack(anchor="w", fill="x", pady=(0, 6))
        _auto_wrap(sub, sub)
    frame = ttk.Frame(parent, style="Card.TFrame", padding=(14, 10))
    frame.pack(fill="x", pady=(2, 4))
    return frame


def row(parent, label: str, hint: str = "", wrap: int = 360) -> ttk.Frame:
    """A label (+ hint) on the left and a control area on the right. Returns the control area."""
    fr = ttk.Frame(parent, style="Card.TFrame")
    fr.pack(fill="x", pady=4)
    right = ttk.Frame(fr, style="Card.TFrame")
    right.pack(side="right", anchor="center")  # packed first so controls always get their full width
    left = ttk.Frame(fr, style="Card.TFrame")
    left.pack(side="left", fill="x", expand=True, padx=(0, 12))
    ttk.Label(left, text=label, style="Card.TLabel").pack(anchor="w")
    if hint:
        h = ttk.Label(left, text=hint, style="CardMuted.TLabel", wraplength=wrap, justify="left")
        h.pack(anchor="w", fill="x")
        _auto_wrap(h, left)
    return right


class HotkeyField(ttk.Frame):
    """Shows a hotkey with Change / Clear buttons. Change captures the next key combination."""

    def __init__(self, parent, value: str, capture: Callable[[], str], on_change: Callable[[str], None] | None = None,
                 allow_clear: bool = True, style: str = "Card.TFrame"):
        super().__init__(parent, style=style)
        self.value = normalize(value)
        self._capture = capture
        self._on_change = on_change
        self.display = ttk.Label(self, text=pretty(self.value), style="Key.TLabel", width=22, anchor="center")
        self.display.pack(side="left", padx=(0, 8))
        self.btn = ttk.Button(self, text="Change", width=9, command=self.start_capture)
        self.btn.pack(side="left")
        clear = ttk.Button(self, text="Clear", width=6, command=lambda: self.set(""), style="Ghost.TButton")
        clear.pack(side="left", padx=(6, 0))
        if not allow_clear:
            clear.configure(state="disabled", text="")

    def set(self, value: str) -> None:
        self.value = normalize(value)
        self.display.configure(text=pretty(self.value))
        if self._on_change:
            self._on_change(self.value)

    def start_capture(self) -> None:
        self.btn.configure(text="Press keys...", state="disabled")
        self.display.configure(text="Waiting for keys (Esc = cancel)")

        def worker():
            try:
                got = self._capture()
            except Exception:  # noqa: BLE001
                got = None
            self.after(0, lambda: self._done(got))

        threading.Thread(target=worker, daemon=True).start()

    def _done(self, got: str | None) -> None:
        self.btn.configure(text="Change", state="normal")
        if got and got != "esc":
            self.set(got)
        else:
            self.display.configure(text=pretty(self.value))
