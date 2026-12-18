"""Modes page: list + editor."""

from __future__ import annotations

import copy
import logging
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any

from ... import config as config_mod
from ... import context as context_mod
from ...claude_formatter import format_with_claude
from ... import textclean
from ...osinfo import PRIMARY_LABEL, app_examples
from ...paster import apply_replacements
from ..theme import font_size, style_text
from ..widgets import HotkeyField, ScrollableFrame, _auto_wrap, row, section
from .common import KINDS, _lang_choices

log = logging.getLogger(__name__)


class ModesPage:
    """Mixin for SettingsWindow."""

    # ================================================================== Modes
    def _build_modes(self):
        page = ttk.Frame(self.content, padding=(26, 14, 26, 8))
        left = ttk.Frame(page, width=270)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.mode_list = tk.Listbox(left, exportselection=False, height=18)
        style_text(self.mode_list, self.p)
        self.mode_list.configure(font=(self.app_font(), font_size(11)))
        self.mode_list.pack(fill="both", expand=True)
        self.mode_list.bind("<<ListboxSelect>>", lambda e: self._on_mode_select())
        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=(8, 0))
        for col in range(3):
            btns.columnconfigure(col, weight=1, uniform="b")
        for i, (text, cmd) in enumerate((("Add", self._mode_add), ("Copy", self._mode_dup),
                                         ("Delete", self._mode_del), ("▲ Up", lambda: self._mode_move(-1)),
                                         ("▼ Down", lambda: self._mode_move(1)))):
            ttk.Button(btns, text=text, style="Ghost.TButton", command=cmd).grid(
                row=i // 3, column=i % 3, sticky="ew", padx=2, pady=2)
        ttk.Button(btns, text="Default ★", command=self._mode_default).grid(row=1, column=2, sticky="ew", padx=2, pady=2)
        ttk.Label(left, text="★ default mode   ⌘ voice command", style="Muted.TLabel").pack(anchor="w", pady=(6, 0))

        self.mode_form_host = ttk.Frame(page)
        self.mode_form_host.pack(side="left", fill="both", expand=True, padx=(18, 0))
        self._refresh_mode_list(select=self.cfg["mode"])
        return page

    def _refresh_mode_list(self, select: str | None = None) -> None:
        keys = list(self.cfg["modes"])
        self.mode_list.delete(0, "end")
        for k in keys:
            spec = self.cfg["modes"][k]
            star = "  ★" if k == self.cfg["mode"] else ""
            kind = "  ⌘" if spec.get("kind") == "command" else ""
            self.mode_list.insert("end", f"  {spec['label']}{kind}{star}")
        select = select or self.mode_key or keys[0]
        if select in keys:
            i = keys.index(select)
            self.mode_list.selection_clear(0, "end")
            self.mode_list.selection_set(i)
            self.mode_list.see(i)
            if select != self.mode_key:
                self._load_mode_form(select)

    def _on_mode_select(self) -> None:
        sel = self.mode_list.curselection()
        if not sel:
            return
        key = list(self.cfg["modes"])[sel[0]]
        if key != self.mode_key:
            self._commit_mode_form()
            self._load_mode_form(key)

    def _load_mode_form(self, key: str) -> None:
        for child in self.mode_form_host.winfo_children():
            child.destroy()
        self.mode_key = key
        spec = self.cfg["modes"][key]
        sf = ScrollableFrame(self.mode_form_host)
        sf.set_bg(self.p["bg"])
        sf.body.configure(padding=(0, 0, 12, 12))
        sf.pack(fill="both", expand=True)
        b = sf.body
        f: dict[str, Any] = {}
        self.mode_form = f

        s = section(b, "Basics")
        r = row(s, "Name")
        f["label"] = tk.StringVar(value=spec["label"])
        ttk.Entry(r, textvariable=f["label"], width=34).pack(side="left")
        r = row(s, "Type", "Voice command: select text, speak an instruction ('make this formal'), "
                "and the selection is replaced.")
        f["kind"] = spec.get("kind", "dictation")
        self.combo(r, list(KINDS.items()), f["kind"], lambda v: f.__setitem__("kind", v), width=26)
        f["use_claude"] = tk.BooleanVar(value=spec["use_claude"])
        ttk.Checkbutton(s, text="Process with Claude (off = paste what Whisper heard)",
                        variable=f["use_claude"]).pack(anchor="w", pady=3)
        f["smart_skip"] = tk.BooleanVar(value=spec.get("smart_skip", False))
        ttk.Checkbutton(s, text="Smart Clean: skip Claude when the text is already clean",
                        variable=f["smart_skip"]).pack(anchor="w", pady=3)
        note = ttk.Label(s, text="About 1 s instead of 3. Claude is still used when it hears fillers, hesitations, "
                         "self-corrections, repeated words or a long text. Dictation modes only.",
                         style="CardMuted.TLabel", wraplength=360, justify="left")
        note.pack(anchor="w", fill="x", padx=(24, 0))
        _auto_wrap(note, note)

        s = section(b, "Instructions for Claude", "Describe how your speech should be rewritten. "
                    "Claude only rewrites; it won't answer what you say.")
        f["prompt"] = self.text_box(s, 7, spec.get("prompt", ""))
        r = row(s, "Claude model", "Haiku is fastest. Sonnet/Opus write better but use more of your plan.")
        f["claude_model"] = spec.get("claude_model")
        self.combo(r, [(None, f"Default ({self.cfg['claude_model']})")] + [(m, m.capitalize()) for m in config_mod.CLAUDE_MODELS],
                   f["claude_model"], lambda v: f.__setitem__("claude_model", v), width=20)

        s = section(b, "Speech recognition")
        r = row(s, "Language")
        f["language"] = spec.get("language", "__default__")
        self.combo(r, _lang_choices(True), f["language"], lambda v: f.__setitem__("language", v), width=26)
        f["translate"] = tk.BooleanVar(value=spec.get("translate", False))
        ttk.Checkbutton(s, text="Whisper translates to English while transcribing (works without Claude)",
                        variable=f["translate"]).pack(anchor="w", pady=3)

        s = section(b, "Activation")
        r = row(s, "Shortcut for this mode", "Dictates straight into this mode.")
        f["hotkey"] = HotkeyField(r, spec.get("hotkey", ""), self.engine.hotkeys.capture)
        f["hotkey"].pack(side="right")
        r = row(s, "Use automatically in these apps", f"Program names, comma separated ({app_examples()}).")
        f["auto_apps"] = tk.StringVar(value=", ".join(spec.get("auto_apps") or []))
        ttk.Entry(r, textvariable=f["auto_apps"], width=30).pack(side="left", padx=(0, 6))
        mb = ttk.Menubutton(r, text="Pick app")
        menu = tk.Menu(mb, tearoff=False, background=self.p["input"], foreground=self.p["text"],
                       activebackground=self.p["accent"], activeforeground="#fff")
        mb["menu"] = menu

        def fill_menu():
            menu.delete(0, "end")
            apps = context_mod.running_apps() or ["(no apps found)"]
            for a in apps:
                menu.add_command(label=a, command=lambda a=a: self._add_app(f["auto_apps"], a))

        menu.configure(postcommand=fill_menu)
        mb.pack(side="left")

        s = section(b, "Context sent to Claude", "Like superwhisper's Super mode: extra information that helps "
                    "Claude format the text for where you are.")
        ctx = spec.get("context") or {}
        f["ctx_app"] = tk.BooleanVar(value=ctx.get("app", False))
        f["ctx_sel"] = tk.BooleanVar(value=ctx.get("selected_text", False))
        f["ctx_clip"] = tk.BooleanVar(value=ctx.get("clipboard", False))
        ttk.Checkbutton(s, text="Active app and window title", variable=f["ctx_app"]).pack(anchor="w", pady=2)
        ttk.Checkbutton(s, text=f"Selected text (copied with {PRIMARY_LABEL}+C when you stop)", variable=f["ctx_sel"]).pack(anchor="w", pady=2)
        ttk.Checkbutton(s, text="Clipboard contents", variable=f["ctx_clip"]).pack(anchor="w", pady=2)

        s = section(b, "After pasting")
        f["press_enter"] = tk.BooleanVar(value=spec.get("press_enter", False))
        ttk.Checkbutton(s, text="Press Enter (sends the message in chat apps)", variable=f["press_enter"]).pack(anchor="w", pady=2)

        s = section(b, "Try it", "Type a sample as if you had said it. Uses the settings on this page, even unsaved.")
        sample = self.text_box(s, 3, "então tipo eu queria saber se a reunião de amanhã ainda tá de pé né às três da tarde")
        out = ttk.Label(s, text="", style="Card.TLabel", wraplength=560, justify="left")
        btn = ttk.Button(s, text="Run this mode")

        def run_test():
            self._commit_mode_form()
            mspec = copy.deepcopy(self.cfg["modes"][key])
            cfg = copy.deepcopy(self.cfg)
            text = sample.get("1.0", "end").strip()
            btn.configure(state="disabled")
            out.configure(text="Running...")

            def work():
                t = apply_replacements(text, cfg.get("replacements"))
                if not mspec["use_claude"]:
                    return t + "\n\n(Claude is off for this mode: raw text is pasted.)"
                if mspec.get("smart_skip") and mspec["kind"] == "dictation":
                    need, why = textclean.needs_claude(t, int(cfg.get("smart_skip_max_chars", 300)))
                    if not need:
                        return textclean.light_clean(t) + "\n\n(Smart Clean: already clean, Claude skipped.)"
                ctx = {"app": "notepad.exe"} if mspec["context"].get("app") else None
                if mspec["kind"] == "command":
                    ctx = dict(ctx or {}, selected_text="Hi John, the meeting is tomorrow at 3pm.")
                return format_with_claude(t, mspec["prompt"], cfg, context=ctx, kind=mspec["kind"],
                                          model=config_mod.mode_claude_model(cfg, mspec))

            def done(res):
                btn.configure(state="normal")
                out.configure(text=res)

            def fail(exc):
                btn.configure(state="normal")
                out.configure(text=f"Error: {exc}", style="Err.TLabel")

            self._bg(work, done, fail)

        btn.configure(command=run_test)
        btn.pack(anchor="w", pady=(6, 4))
        out.pack(anchor="w", fill="x")

    @staticmethod
    def _add_app(var: tk.StringVar, app: str) -> None:
        apps = [a.strip() for a in var.get().split(",") if a.strip()]
        if app not in apps and not app.startswith("("):
            apps.append(app)
        var.set(", ".join(apps))

    def _commit_mode_form(self) -> None:
        key = self.mode_key
        f = getattr(self, "mode_form", None)
        if not key or not f or key not in self.cfg["modes"]:
            return
        try:
            label = f["label"].get().strip() or "Untitled mode"
            spec = self.cfg["modes"][key]
            spec.update(
                label=label, kind=f["kind"], use_claude=bool(f["use_claude"].get()),
                prompt=f["prompt"].get("1.0", "end").strip(), claude_model=f["claude_model"],
                language=f["language"], translate=bool(f["translate"].get()), hotkey=f["hotkey"].value,
                auto_apps=[a.strip().lower() for a in f["auto_apps"].get().split(",") if a.strip()],
                context={"app": bool(f["ctx_app"].get()), "selected_text": bool(f["ctx_sel"].get()),
                         "clipboard": bool(f["ctx_clip"].get())},
                press_enter=bool(f["press_enter"].get()),
                smart_skip=bool(f["smart_skip"].get()),
            )
        except tk.TclError:  # widgets already destroyed
            return
        if self.current == "modes" and hasattr(self, "mode_list"):
            keys = list(self.cfg["modes"])
            i = keys.index(key)
            star = "  ★" if key == self.cfg["mode"] else ""
            kind = "  ⌘" if spec.get("kind") == "command" else ""
            selected = self.mode_list.curselection()
            self.mode_list.delete(i)
            self.mode_list.insert(i, f"  {label}{kind}{star}")
            self.mode_list.selection_clear(0, "end")
            for idx in selected:
                self.mode_list.selection_set(idx)

    def _new_key(self, base: str) -> str:
        base = "".join(ch for ch in base.lower() if ch.isalnum()) or "mode"
        key, n = base, 2
        while key in self.cfg["modes"]:
            key, n = f"{base}{n}", n + 1
        return key

    def _mode_add(self) -> None:
        self._commit_mode_form()
        key = self._new_key("custom")
        self.cfg["modes"][key] = config_mod.normalize_mode({
            "label": "New mode", "prompt": "Clean up the dictation and keep the speaker's language."})
        self.mode_key = None
        self._refresh_mode_list(select=key)

    def _mode_dup(self) -> None:
        self._commit_mode_form()
        src = self.mode_key
        key = self._new_key(src)
        spec = copy.deepcopy(self.cfg["modes"][src])
        spec.update(label=spec["label"] + " (copy)", hotkey="")
        self.cfg["modes"][key] = spec
        self.mode_key = None
        self._refresh_mode_list(select=key)

    def _mode_del(self) -> None:
        if len(self.cfg["modes"]) <= 1:
            messagebox.showinfo("Claude Dictate", "You need at least one mode.", parent=self.win)
            return
        key = self.mode_key
        if not messagebox.askyesno("Delete mode", f"Delete '{self.cfg['modes'][key]['label']}'?", parent=self.win):
            return
        keys = list(self.cfg["modes"])
        idx = keys.index(key)
        del self.cfg["modes"][key]
        if self.cfg["mode"] == key:
            self.cfg["mode"] = next(iter(self.cfg["modes"]))
        self.mode_key = None
        self.mode_form = None
        remaining = list(self.cfg["modes"])
        self._refresh_mode_list(select=remaining[min(idx, len(remaining) - 1)])

    def _mode_move(self, delta: int) -> None:
        self._commit_mode_form()
        keys = list(self.cfg["modes"])
        i = keys.index(self.mode_key)
        j = i + delta
        if not 0 <= j < len(keys):
            return
        keys[i], keys[j] = keys[j], keys[i]
        self.cfg["modes"] = {k: self.cfg["modes"][k] for k in keys}
        self._refresh_mode_list(select=self.mode_key)

    def _mode_default(self) -> None:
        self._commit_mode_form()
        self.cfg["mode"] = self.mode_key
        self._refresh_mode_list(select=self.mode_key)
        self.set_status(f"'{self.cfg['modes'][self.mode_key]['label']}' is the default mode (save to apply)")

