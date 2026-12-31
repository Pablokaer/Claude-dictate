"""Dictation history in SQLite, with optional audio kept for re-transcription."""

from __future__ import annotations

import sqlite3
import threading
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    mode TEXT,
    app TEXT,
    window_title TEXT,
    raw TEXT,
    final TEXT,
    audio_seconds REAL,
    process_seconds REAL,
    audio_path TEXT,
    error TEXT
)
"""
# Columns added in 2.2 (per-stage timings); existing databases get them on open.
EXTRA_COLUMNS = {
    "whisper_seconds": "REAL",
    "claude_seconds": "REAL",
    "paste_seconds": "REAL",
    "claude_mode": "TEXT",   # off | skipped | warm | cold | error
}


def save_wav(path: Path, audio: np.ndarray, rate: int = 16000) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32767.0


class History:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.audio_dir = self.folder / "recordings"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(self.folder / "history.db"), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute(SCHEMA)
            have = {row[1] for row in self._db.execute("PRAGMA table_info(entries)")}
            for name, kind in EXTRA_COLUMNS.items():
                if name not in have:
                    self._db.execute(f"ALTER TABLE entries ADD COLUMN {name} {kind}")
            self._db.commit()

    def add(self, *, mode: str, app: str = "", window_title: str = "", raw: str = "", final: str = "",
            audio_seconds: float = 0.0, process_seconds: float = 0.0, audio: np.ndarray | None = None,
            error: str = "", limit: int = 500, whisper_seconds: float | None = None,
            claude_seconds: float | None = None, paste_seconds: float | None = None,
            claude_mode: str | None = None) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO entries (ts, mode, app, window_title, raw, final, audio_seconds, process_seconds,"
                " error, whisper_seconds, claude_seconds, paste_seconds, claude_mode)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (time.time(), mode, app, window_title, raw, final, audio_seconds, process_seconds, error,
                 whisper_seconds, claude_seconds, paste_seconds, claude_mode),
            )
            entry_id = cur.lastrowid
            if audio is not None and audio.size:
                path = self.audio_dir / f"{entry_id}.wav"
                save_wav(path, audio)
                self._db.execute("UPDATE entries SET audio_path=? WHERE id=?", (str(path), entry_id))
            self._db.commit()
        self.prune(limit)
        return entry_id

    def list(self, search: str = "", limit: int = 500) -> list[dict[str, Any]]:
        q = "SELECT * FROM entries"
        args: list[Any] = []
        if search:
            q += " WHERE raw LIKE ? OR final LIKE ? OR app LIKE ? OR mode LIKE ?"
            like = f"%{search}%"
            args = [like, like, like, like]
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            return [dict(r) for r in self._db.execute(q, args).fetchall()]

    def get(self, entry_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM entries WHERE id=?", (entry_id,)).fetchone()
        return dict(row) if row else None

    def last(self) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM entries WHERE COALESCE(final, '') != '' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row else None

    def _delete_audio(self, rows) -> None:
        for r in rows:
            if r["audio_path"]:
                Path(r["audio_path"]).unlink(missing_ok=True)

    def delete(self, entry_id: int) -> None:
        with self._lock:
            rows = self._db.execute("SELECT audio_path FROM entries WHERE id=?", (entry_id,)).fetchall()
            self._delete_audio(rows)
            self._db.execute("DELETE FROM entries WHERE id=?", (entry_id,))
            self._db.commit()

    def clear(self) -> None:
        with self._lock:
            rows = self._db.execute("SELECT audio_path FROM entries").fetchall()
            self._delete_audio(rows)
            self._db.execute("DELETE FROM entries")
            self._db.commit()

    def prune(self, limit: int) -> None:
        if limit <= 0:
            return
        with self._lock:
            rows = self._db.execute(
                "SELECT id, audio_path FROM entries ORDER BY id DESC LIMIT -1 OFFSET ?", (limit,)
            ).fetchall()
            if rows:
                self._delete_audio(rows)
                self._db.executemany("DELETE FROM entries WHERE id=?", [(r["id"],) for r in rows])
                self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()


def speed_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Median wait after stopping, overall and per Claude mode, for Settings > Advanced."""
    import statistics

    waits = [r["process_seconds"] for r in rows if r.get("process_seconds") and not r.get("error")]
    by_mode: dict[str, list[float]] = {}
    for r in rows:
        if r.get("claude_mode") and r.get("process_seconds"):
            by_mode.setdefault(r["claude_mode"], []).append(r["process_seconds"])
    return {
        "count": len(waits),
        "median": statistics.median(waits) if waits else None,
        "by_mode": {k: (len(v), statistics.median(v)) for k, v in by_mode.items()},
    }
