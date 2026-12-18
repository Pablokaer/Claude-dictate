"""Vocabulary page: words and replacements."""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import ttk

from ..widgets import section

log = logging.getLogger(__name__)


class VocabularyPage:
    """Mixin for SettingsWindow."""

    # ================================================================== Vocabulary
    def _build_vocabulary(self):
        page, b = self._scroll_page()
        s = section(b, "Vocabulary", "Names, brands and jargon, one per line. Whisper gets them as a hint, and "
                    "Claude is told to spell them exactly.")
        self.vocab_text = self.text_box(s, 8, "\n".join(self.cfg.get("vocabulary") or []))
        sbar = ttk.Frame(s, style="Card.TFrame")
        sbar.pack(fill="x", pady=(6, 0))
        ttk.Button(sbar, text="Suggest from my history", style="Ghost.TButton",
                   command=self._suggest_vocab).pack(side="left")
        self.vocab_hint = ttk.Label(sbar, text="", style="CardMuted.TLabel")
        self.vocab_hint.pack(side="left", padx=8)
        self.vocab_suggest = ttk.Frame(s, style="Card.TFrame")  # filled on demand
        self.vocab_suggest.pack(fill="x")

        s = section(b, "Replacements", "Fix words Whisper keeps getting wrong, e.g. 'cloud code' → 'Claude Code'. "
                    "Applied before and after Claude, ignoring upper/lower case.")
        self.rep_tree = ttk.Treeview(s, columns=("from", "to"), show="headings", height=7)
        self.rep_tree.heading("from", text="When I say")
        self.rep_tree.heading("to", text="Write")
        self.rep_tree.column("from", width=260)
        self.rep_tree.column("to", width=260)
        self.rep_tree.pack(fill="x")
        for rule in self.cfg.get("replacements") or []:
            self.rep_tree.insert("", "end", values=(rule.get("from", ""), rule.get("to", "")))
        add = ttk.Frame(s, style="Card.TFrame")
        add.pack(fill="x", pady=(8, 0))
        fvar, tvar = tk.StringVar(), tk.StringVar()
        self.vars["rep_from"], self.vars["rep_to"] = fvar, tvar
        ttk.Entry(add, textvariable=fvar, width=20).pack(side="left")
        ttk.Label(add, text="  →  ", style="Card.TLabel").pack(side="left")
        ttk.Entry(add, textvariable=tvar, width=20).pack(side="left")

        def add_rule():
            if fvar.get().strip():
                self.rep_tree.insert("", "end", values=(fvar.get().strip(), tvar.get()))
                fvar.set("")
                tvar.set("")
                self._commit_vocab()

        def remove_rule():
            for item in self.rep_tree.selection():
                self.rep_tree.delete(item)
            self._commit_vocab()

        ttk.Button(add, text="Add", command=add_rule).pack(side="left", padx=8)
        ttk.Button(add, text="Remove selected", style="Ghost.TButton", command=remove_rule).pack(side="left")
        return page

    def _suggest_vocab(self) -> None:
        from ...vocab import suggest

        for child in self.vocab_suggest.winfo_children():
            child.destroy()
        rows = self.engine.history.list(limit=500) if self.engine.history else []
        current = [w.strip() for w in self.vocab_text.get("1.0", "end").splitlines() if w.strip()]
        found = suggest(rows, current)
        if not found:
            self.vocab_hint.configure(text="No suggestions yet: dictate a bit more first.")
            return
        self.vocab_hint.configure(text="Tick the ones to add:")
        picks: list[tuple[str, tk.BooleanVar]] = []
        grid = ttk.Frame(self.vocab_suggest, style="Card.TFrame")
        grid.pack(fill="x", pady=(6, 0))
        for i, (term, why) in enumerate(found):
            var = tk.BooleanVar(value=False)
            picks.append((term, var))
            ttk.Checkbutton(grid, text=f"{term}   ({why})", variable=var).grid(
                row=i // 2, column=i % 2, sticky="w", padx=(0, 18), pady=1)

        def add_selected():
            chosen = [t for t, v in picks if v.get()]
            if chosen:
                text = self.vocab_text.get("1.0", "end").rstrip("\n")
                self.vocab_text.delete("1.0", "end")
                self.vocab_text.insert("1.0", "\n".join([text] + chosen if text else chosen))
                self._commit_vocab()
                self.set_status(f"Added {len(chosen)} word(s) to Vocabulary (save to apply)")
            for child in self.vocab_suggest.winfo_children():
                child.destroy()
            self.vocab_hint.configure(text="")

        ttk.Button(self.vocab_suggest, text="Add selected", command=add_selected).pack(anchor="w", pady=(6, 0))

    def _commit_vocab(self) -> None:
        if hasattr(self, "vocab_text") and self.vocab_text.winfo_exists():
            words = [w.strip() for w in self.vocab_text.get("1.0", "end").splitlines() if w.strip()]
            self.cfg["vocabulary"] = words
        if hasattr(self, "rep_tree") and self.rep_tree.winfo_exists():
            self.cfg["replacements"] = [
                {"from": str(self.rep_tree.item(i, "values")[0]), "to": str(self.rep_tree.item(i, "values")[1])}
                for i in self.rep_tree.get_children()
            ]

