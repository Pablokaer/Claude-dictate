"""History and file transcription pages."""

from __future__ import annotations

import logging
import os
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ...paster import copy_to_clipboard
from ..theme import style_text
from ..widgets import ScrollableFrame, row, section

log = logging.getLogger(__name__)


def describe_timing(e: dict) -> str:
    """'Waited 1.4 s after stopping: Whisper 0.3 s, Claude 1.0 s (pre-warmed), paste 0.0 s.'"""
    if not e or not e.get("process_seconds"):
        return ""
    parts = []
    if e.get("whisper_seconds") is not None:
        parts.append(f"Whisper {e['whisper_seconds']:.1f} s")
    mode = e.get("claude_mode")
    if mode in ("warm", "cold"):
        parts.append(f"Claude {e.get('claude_seconds') or 0:.1f} s ({'pre-warmed' if mode == 'warm' else 'cold start'})")
    elif mode == "skipped":
        parts.append("Claude skipped by Smart Clean")
    elif mode == "error":
        parts.append("Claude failed")
    if e.get("paste_seconds") is not None:
        parts.append(f"paste {e['paste_seconds']:.1f} s")
    head = f"Waited {e['process_seconds']:.1f} s after stopping"
    return head + (": " + ", ".join(parts) + "." if parts else ".") + (
        f"  Recorded {e['audio_seconds']:.0f} s." if e.get("audio_seconds") else "")


class HistoryPage:
    """Mixin for SettingsWindow."""

    # ================================================================== History
    def _build_history(self):
        page = ttk.Frame(self.content, padding=(26, 12, 26, 8))
        top = ttk.Frame(page)
        top.pack(fill="x")
        self.hist_search = tk.StringVar()
        ent = ttk.Entry(top, textvariable=self.hist_search, width=32)
        ent.pack(side="left")
        ent.bind("<Return>", lambda e: self.refresh_history())
        ttk.Button(top, text="Search", command=self.refresh_history).pack(side="left", padx=6)
        ttk.Button(top, text="Clear history", style="Danger.TButton", command=self._hist_clear).pack(side="right")
        ttk.Button(top, text="Transcribe a file...", command=self.open_file_dialog, width=18).pack(side="right", padx=8)

        opts = ttk.Frame(page)
        opts.pack(fill="x", pady=(8, 6))
        self.check(opts, "history_enabled", "Keep history", style="Plain.TCheckbutton").pack(side="left")
        self.check(opts, "keep_audio", "Keep audio (lets you re-transcribe with other modes)",
                   style="Plain.TCheckbutton").pack(side="left", padx=14)
        ttk.Label(opts, text="Keep last").pack(side="left", padx=(14, 4))
        self.spin(opts, "history_limit", 10, 100000, 50)

        cols = ("time", "mode", "app", "wait", "text")
        self.hist_tree = ttk.Treeview(page, columns=cols, show="headings", height=10, selectmode="browse")
        for c, w, t in (("time", 120, "When"), ("mode", 120, "Mode"), ("app", 110, "App"), ("wait", 70, "Wait"),
                        ("text", 400, "Text")):
            self.hist_tree.heading(c, text=t)
            self.hist_tree.column(c, width=w, stretch=(c == "text"))
        self.hist_tree.bind("<<TreeviewSelect>>", lambda e: self._hist_show())

        acts = ttk.Frame(page)
        acts.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(acts, text="Copy final", command=lambda: self._hist_copy("final")).pack(side="left")
        ttk.Button(acts, text="Copy raw", style="Ghost.TButton", command=lambda: self._hist_copy("raw")).pack(side="left", padx=6)
        ttk.Button(acts, text="Delete", style="Ghost.TButton", command=self._hist_delete).pack(side="left")
        ttk.Button(acts, text="Re-process", command=self._hist_reprocess).pack(side="right")
        modes = [(k, v["label"]) for k, v in self.engine.cfg["modes"].items() if v.get("kind") != "command"]
        self.hist_mode = modes[0][0] if modes else None
        holder = ttk.Frame(acts)
        holder.pack(side="right", padx=6)
        self.combo(holder, modes, self.hist_mode, lambda v: setattr(self, "hist_mode", v), width=22)

        detail = ttk.Frame(page)
        detail.pack(side="bottom", fill="x", pady=(8, 0))
        detail.columnconfigure(0, weight=1, uniform="d")
        detail.columnconfigure(1, weight=1, uniform="d")
        ttk.Label(detail, text="Final text", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(detail, text="Raw transcript", style="Muted.TLabel").grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.hist_final = tk.Text(detail, height=6)
        style_text(self.hist_final, self.p)
        self.hist_final.grid(row=1, column=0, sticky="nsew")
        self.hist_raw = tk.Text(detail, height=6)
        style_text(self.hist_raw, self.p)
        self.hist_raw.grid(row=1, column=1, sticky="nsew", padx=(10, 0))
        self.hist_timing = ttk.Label(detail, text="", style="Muted.TLabel")
        self.hist_timing.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.hist_tree.pack(fill="both", expand=True)  # after the bottom panels so they keep their space
        self._hist_rows: dict[str, dict] = {}
        return page

    def refresh_history(self) -> None:
        if not hasattr(self, "hist_tree") or not self.hist_tree.winfo_exists() or not self.engine.history:
            return
        self.hist_tree.delete(*self.hist_tree.get_children())
        self._hist_rows = {}
        for e in self.engine.history.list(self.hist_search.get().strip(), 1000):
            label = self.engine.cfg["modes"].get(e["mode"], {}).get("label", e["mode"])
            text = (e["final"] or e["raw"] or "").replace("\n", " ")
            if e["error"]:
                text = f"[{e['error'][:40]}] " + text
            wait = f"{e['process_seconds']:.1f}s" if e.get("process_seconds") else ""
            iid = self.hist_tree.insert("", "end", values=(
                time.strftime("%d %b %H:%M", time.localtime(e["ts"])), label, e["app"] or "", wait, text[:200]))
            self._hist_rows[iid] = e

    def _hist_selected(self) -> dict | None:
        sel = self.hist_tree.selection()
        return self._hist_rows.get(sel[0]) if sel else None

    def _hist_show(self) -> None:
        e = self._hist_selected()
        for box, key in ((self.hist_final, "final"), (self.hist_raw, "raw")):
            box.delete("1.0", "end")
            if e:
                box.insert("1.0", e[key] or "")
        self.hist_timing.configure(text=describe_timing(e) if e else "")

    def _hist_copy(self, key: str) -> None:
        e = self._hist_selected()
        if e:
            copy_to_clipboard(e[key] or "")
            self.set_status("Copied to clipboard")

    def _hist_delete(self) -> None:
        e = self._hist_selected()
        if e:
            self.engine.history.delete(e["id"])
            self.refresh_history()

    def _hist_clear(self) -> None:
        if messagebox.askyesno("Clear history", "Delete all history and saved audio?", parent=self.win):
            self.engine.history.clear()
            self.refresh_history()

    def _hist_reprocess(self) -> None:
        e = self._hist_selected()
        if not e or not self.hist_mode:
            return
        self.set_status("Re-processing...")
        self._bg(lambda: self.engine.reprocess(e["id"], self.hist_mode),
                 lambda text: (copy_to_clipboard(text), self.set_status("Done - result copied to clipboard"),
                               self.refresh_history()))

    # ================================================================== File transcription
    def open_file_dialog(self) -> None:
        """A separate window for transcribing an audio or video file (opened from History or Home)."""
        win = getattr(self, "file_win", None)
        if win is not None and win.winfo_exists():
            win.deiconify()
            win.lift()
            return
        win = tk.Toplevel(self.win)
        win.title("Claude Dictate - Transcribe a file")
        win.geometry("820x640")
        win.configure(background=self.p["bg"])
        win.transient(self.win)
        self.file_win = win
        sf = ScrollableFrame(win)
        sf.set_bg(self.p["bg"])
        sf.pack(fill="both", expand=True)
        self._file_sections(sf.body)
        win.lift()
        win.focus_force()

    def _file_sections(self, b) -> None:
        s = section(b, "Audio or video file", "MP3, WAV, M4A, OGG, FLAC, MP4, MKV, MOV, WEBM... Transcribed locally "
                    "with Whisper, then optionally formatted by a mode.")
        r = ttk.Frame(s, style="Card.TFrame")
        r.pack(fill="x", pady=4)
        self.file_var = tk.StringVar()
        ttk.Entry(r, textvariable=self.file_var, width=60).pack(side="left", padx=(0, 6))
        ttk.Button(r, text="Browse", style="Ghost.TButton", command=self._file_browse).pack(side="left")
        r = row(s, "Mode")
        modes = [(k, v["label"]) for k, v in self.engine.cfg["modes"].items() if v.get("kind") != "command"]
        self.file_mode = "voice" if "voice" in dict(modes) else modes[0][0]
        self.combo(r, modes, self.file_mode, lambda v: setattr(self, "file_mode", v), width=24)
        bar = ttk.Frame(s, style="Card.TFrame")
        bar.pack(fill="x", pady=(8, 4))
        self.file_btn = ttk.Button(bar, text="Transcribe", command=self._file_run)
        self.file_btn.pack(side="left")
        self.file_info = ttk.Label(bar, text="", style="CardMuted.TLabel")
        self.file_info.pack(side="right")
        self.file_prog = ttk.Progressbar(bar, mode="indeterminate", length=260)  # shown only while running

        s = section(b, "Result")
        self.file_out = self.text_box(s, 16)
        acts = ttk.Frame(s, style="Card.TFrame")
        acts.pack(fill="x", pady=(6, 0))
        ttk.Button(acts, text="Copy", command=lambda: (copy_to_clipboard(self.file_out.get("1.0", "end").strip()),
                                                       self.set_status("Copied to clipboard"))).pack(side="left")
        ttk.Button(acts, text="Save as .txt", style="Ghost.TButton", command=self._file_save).pack(side="left", padx=8)

    def _file_browse(self) -> None:
        path = filedialog.askopenfilename(parent=self.file_win, title="Choose an audio or video file", filetypes=[
            ("Audio / video", "*.mp3 *.wav *.m4a *.ogg *.opus *.flac *.aac *.wma *.mp4 *.mkv *.mov *.webm *.avi"),
            ("All files", "*.*")])
        if path:
            self.file_var.set(path)

    def _file_run(self) -> None:
        path = self.file_var.get().strip()
        if not path or not os.path.exists(path):
            self.set_status("Choose a file first", True)
            return
        self.file_btn.configure(state="disabled")
        self.file_prog.pack(side="left", padx=12)
        self.file_prog.start(12)
        self.file_out.delete("1.0", "end")
        self.file_info.configure(text="Transcribing...")
        root = self.app.root

        def on_segment(seg):
            root.after(0, lambda: (self.file_out.insert("end", seg.text.strip() + " "), self.file_out.see("end"),
                                   self.file_info.configure(text=f"{int(seg.end) // 60}:{int(seg.end) % 60:02d} transcribed")))

        def done(res):
            raw, final = res
            self.file_prog.stop()
            self.file_prog.pack_forget()
            self.file_btn.configure(state="normal")
            self.file_out.delete("1.0", "end")
            self.file_out.insert("1.0", final or raw)
            self.file_info.configure(text=f"Done - {len(raw.split())} words")

        def fail(exc):
            self.file_prog.stop()
            self.file_prog.pack_forget()
            self.file_btn.configure(state="normal")
            self.file_info.configure(text=f"Failed: {exc}")

        mode = self.file_mode
        self._bg(lambda: self.engine.transcribe_file(path, mode, on_segment), done, fail)

    def _file_save(self) -> None:
        src = self.file_var.get().strip()
        initial = os.path.splitext(os.path.basename(src))[0] + ".txt" if src else "transcript.txt"
        path = filedialog.asksaveasfilename(parent=self.file_win, defaultextension=".txt", initialfile=initial,
                                            filetypes=[("Text", "*.txt")])
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.file_out.get("1.0", "end").strip() + "\n")
            self.set_status(f"Saved {path}")

