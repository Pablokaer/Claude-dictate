"""A self-contained ttk theme (dark / light) built on 'clam'."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ..osinfo import mono_font

PALETTES = {
    "dark": dict(bg="#16161a", side="#0f0f12", card="#1f1f25", border="#2d2d35", text="#ececf1",
                 muted="#9a9aa8", accent="#d97757", accent_hi="#e8896a", accent_text="#ffffff",
                 input="#26262d", select="#3a2a24", danger="#e5534b", key="#2b2b33", ok="#4caf7a"),
    "light": dict(bg="#f6f5f2", side="#ebe9e3", card="#ffffff", border="#dedbd2", text="#1d1d1f",
                  muted="#6b6b70", accent="#c4623f", accent_hi="#d4734f", accent_text="#ffffff",
                  input="#faf9f7", select="#f6dfd4", danger="#c93c34", key="#efede8", ok="#2e8b57"),
}


def ui_font_family() -> str:
    if sys.platform == "win32":
        return "Segoe UI"
    return "Helvetica Neue" if sys.platform == "darwin" else "DejaVu Sans"


# Tk on macOS draws 1 pt as 1 screen point (Windows: 96/72 px), so sizes need a bump there.
FONT_SCALE = 1.3 if sys.platform == "darwin" else 1.0


def font_size(points: int) -> int:
    return max(1, round(points * FONT_SCALE))


def apply_theme(root: tk.Misc, name: str = "dark") -> dict[str, str]:
    p = PALETTES.get(name, PALETTES["dark"])
    fam = ui_font_family()
    for fname in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            tkfont.nametofont(fname).configure(family=fam, size=font_size(10))
        except tk.TclError:
            pass

    s = ttk.Style(root)
    s.theme_use("clam")
    base = dict(background=p["bg"], foreground=p["text"], bordercolor=p["border"], lightcolor=p["bg"],
                darkcolor=p["bg"], troughcolor=p["input"], fieldbackground=p["input"],
                selectbackground=p["accent"], selectforeground=p["accent_text"], insertcolor=p["text"],
                focuscolor=p["accent"], font=(fam, font_size(10)))
    s.configure(".", **base)
    s.configure("TFrame", background=p["bg"])
    s.configure("Side.TFrame", background=p["side"])
    s.configure("Card.TFrame", background=p["card"], bordercolor=p["border"], relief="solid", borderwidth=0)
    s.configure("TLabel", background=p["bg"], foreground=p["text"])
    s.configure("Title.TLabel", font=(fam, font_size(18), "bold"))
    s.configure("Section.TLabel", font=(fam, font_size(11), "bold"))
    s.configure("Muted.TLabel", foreground=p["muted"], font=(fam, font_size(9)))
    s.configure("Card.TLabel", background=p["card"])
    s.configure("CardMuted.TLabel", background=p["card"], foreground=p["muted"], font=(fam, font_size(9)))
    s.configure("CardBold.TLabel", background=p["card"], font=(fam, font_size(10), "bold"))
    s.configure("Brand.TLabel", background=p["side"], foreground=p["text"], font=(fam, font_size(12), "bold"))
    s.configure("SideMuted.TLabel", background=p["side"], foreground=p["muted"], font=(fam, font_size(9)))
    s.configure("Status.TLabel", foreground=p["muted"], font=(fam, font_size(9)))
    s.configure("Ok.TLabel", background=p["card"], foreground=p["ok"])
    s.configure("Err.TLabel", background=p["card"], foreground=p["danger"])
    s.configure("Key.TLabel", background=p["key"], foreground=p["text"], padding=(10, 5),
                font=(mono_font(), font_size(10), "bold"))

    s.configure("TButton", background=p["accent"], foreground=p["accent_text"], bordercolor=p["accent"],
                lightcolor=p["accent"], darkcolor=p["accent"], padding=(12, 5), relief="flat")
    s.map("TButton", background=[("disabled", p["border"]), ("pressed", p["accent"]), ("active", p["accent_hi"])],
          foreground=[("disabled", p["muted"])], bordercolor=[("active", p["accent_hi"])],
          lightcolor=[("active", p["accent_hi"])], darkcolor=[("active", p["accent_hi"])])
    s.configure("Ghost.TButton", background=p["card"], foreground=p["text"], bordercolor=p["border"],
                lightcolor=p["card"], darkcolor=p["card"])
    s.map("Ghost.TButton", background=[("active", p["input"])], lightcolor=[("active", p["input"])],
          darkcolor=[("active", p["input"])], bordercolor=[("active", p["accent"])])
    s.configure("Danger.TButton", background=p["card"], foreground=p["danger"], bordercolor=p["danger"],
                lightcolor=p["card"], darkcolor=p["card"])
    s.map("Danger.TButton", background=[("active", p["input"])])

    s.layout("Nav.TRadiobutton", [("Radiobutton.padding", {"sticky": "nswe", "children": [
        ("Radiobutton.label", {"sticky": "w"})]})])
    s.configure("Nav.TRadiobutton", background=p["side"], foreground=p["muted"], padding=(18, 9), font=(fam, font_size(10)))
    s.map("Nav.TRadiobutton", background=[("selected", p["card"]), ("active", p["bg"])],
          foreground=[("selected", p["text"]), ("active", p["text"])])

    for w in ("TCheckbutton", "TRadiobutton"):
        s.configure(w, background=p["card"], foreground=p["text"], indicatorbackground=p["input"],
                    indicatorforeground=p["accent"], upperbordercolor=p["border"], lowerbordercolor=p["border"])
        s.map(w, background=[("active", p["card"])], indicatorbackground=[("selected", p["accent"])],
              indicatorforeground=[("selected", p["accent_text"])])
    s.configure("Plain.TCheckbutton", background=p["bg"])
    s.map("Plain.TCheckbutton", background=[("active", p["bg"])])

    for w in ("TEntry", "TCombobox", "TSpinbox"):
        s.configure(w, fieldbackground=p["input"], foreground=p["text"], bordercolor=p["border"],
                    lightcolor=p["input"], darkcolor=p["input"], arrowcolor=p["muted"], padding=5,
                    background=p["input"])
        s.map(w, bordercolor=[("focus", p["accent"])], fieldbackground=[("readonly", p["input"])],
              foreground=[("disabled", p["muted"])], selectbackground=[("readonly", p["input"])],
              selectforeground=[("readonly", p["text"])])
    root.option_add("*TCombobox*Listbox.background", p["input"])
    root.option_add("*TCombobox*Listbox.foreground", p["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", p["accent"])
    root.option_add("*TCombobox*Listbox.selectForeground", p["accent_text"])
    root.option_add("*TCombobox*Listbox.font", (fam, font_size(10)))

    s.configure("Treeview", background=p["card"], fieldbackground=p["card"], foreground=p["text"],
                bordercolor=p["border"], rowheight=26)
    s.map("Treeview", background=[("selected", p["select"])], foreground=[("selected", p["text"])])
    s.configure("Treeview.Heading", background=p["bg"], foreground=p["muted"], bordercolor=p["border"],
                relief="flat", font=(fam, font_size(9), "bold"))
    s.map("Treeview.Heading", background=[("active", p["input"])])
    s.configure("Vertical.TScrollbar", background=p["border"], troughcolor=p["bg"], bordercolor=p["bg"],
                arrowcolor=p["muted"], lightcolor=p["border"], darkcolor=p["border"])
    s.configure("Horizontal.TProgressbar", background=p["accent"], troughcolor=p["input"],
                bordercolor=p["border"], lightcolor=p["accent"], darkcolor=p["accent"])
    s.configure("TSeparator", background=p["border"])
    root.configure(background=p["bg"]) if isinstance(root, (tk.Tk, tk.Toplevel)) else None
    return p


def style_text(widget: tk.Text | tk.Listbox, p: dict[str, str], card: bool = False) -> None:
    opts = dict(background=p["input"], foreground=p["text"], highlightthickness=1,
                highlightbackground=p["border"], highlightcolor=p["accent"], relief="flat",
                selectbackground=p["accent"], selectforeground=p["accent_text"], font=(ui_font_family(), font_size(10)))
    if isinstance(widget, tk.Text):
        opts.update(insertbackground=p["text"], padx=8, pady=6, wrap="word")
    else:
        opts.update(activestyle="none")
    widget.configure(**opts)
