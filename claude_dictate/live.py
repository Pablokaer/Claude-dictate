"""Transcribe while the user is still speaking.

Every half second the recording so far is checked for a natural pause. When one is found
(and enough new audio has piled up) that stretch is transcribed in the background. When the
user stops, only the audio after the last pause is left to transcribe, so the wait after
stopping no longer grows with the length of the dictation, and a bigger, more accurate
Whisper model costs no visible time.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)

RATE = 16000
FRAME = 480            # 30 ms analysis frames
MIN_PAUSE = 0.45       # seconds of quiet that count as a pause between sentences


def frame_rms(audio: np.ndarray) -> np.ndarray:
    n = audio.size // FRAME
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    frames = audio[: n * FRAME].reshape(n, FRAME)
    return np.sqrt(np.mean(frames * frames, axis=1))


def _speech_spans(audio: np.ndarray) -> list[tuple[int, int]] | None:
    """Speech regions from Silero VAD (bundled with faster-whisper), or None if unavailable."""
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        stamps = get_speech_timestamps(
            audio, VadOptions(min_silence_duration_ms=int(MIN_PAUSE * 1000), speech_pad_ms=60))
        return [(int(t["start"]), int(t["end"])) for t in stamps]
    except Exception:  # noqa: BLE001
        return None


def _energy_quiet(audio: np.ndarray, silence: float) -> np.ndarray:
    rms = frame_rms(audio)
    floor = float(np.percentile(rms, 10))
    median = float(np.median(rms))
    # adaptive, but never above half the typical level: continuous speech has no "quiet" frames
    threshold = max(silence, min(floor * 2.5, median * 0.5))
    return rms < threshold


def _energy_spans(audio: np.ndarray, silence: float) -> list[tuple[int, int]]:
    quiet = _energy_quiet(audio, silence)
    spans, start = [], None
    for i, q in enumerate(np.append(quiet, True)):
        if not q and start is None:
            start = i
        elif q and start is not None:
            spans.append((start * FRAME, i * FRAME))
            start = None
    # merge speech separated by less than a pause
    merged: list[tuple[int, int]] = []
    for s0, e0 in spans:
        if merged and s0 - merged[-1][1] < MIN_PAUSE * RATE:
            merged[-1] = (merged[-1][0], e0)
        else:
            merged.append((s0, e0))
    return merged


def find_cut(audio: np.ndarray, min_s: float, max_s: float, silence: float = 0.01,
             use_vad: bool = True) -> int | None:
    """Sample index where it's safe to cut: the middle of the last pause after `min_s`.
    If the audio exceeds `max_s` without a pause, the quietest moment near the end.
    None means: keep waiting."""
    if audio.size < min_s * RATE:
        return None
    spans = _speech_spans(audio) if use_vad else None
    if spans is None:
        spans = _energy_spans(audio, silence)
    if not spans:
        return audio.size  # nothing but silence: commit it without transcribing
    gaps = [(spans[i][1], spans[i + 1][0]) for i in range(len(spans) - 1)]
    if audio.size - spans[-1][1] >= MIN_PAUSE * RATE:
        gaps.append((spans[-1][1], audio.size))  # the user is pausing right now
    candidates = [(g0 + g1) // 2 for g0, g1 in gaps
                  if g1 - g0 >= MIN_PAUSE * RATE * 0.9 and (g0 + g1) // 2 >= min_s * RATE]
    if candidates:
        return candidates[-1]
    if audio.size >= max_s * RATE:
        rms = frame_rms(audio)
        window_start = max(int(min_s * RATE / FRAME), rms.size - int(5 * RATE / FRAME))
        return (window_start + int(np.argmin(rms[window_start:]))) * FRAME
    return None


class LiveTranscriber:
    """Runs alongside a recording; `finish()` returns the full transcript."""

    def __init__(self, recorder, transcribe: Callable[[np.ndarray, str], str], *,
                 min_chunk: float = 6.0, max_chunk: float = 25.0, silence: float = 0.01,
                 poll: float = 0.5):
        self.recorder = recorder
        self.transcribe = transcribe      # (audio, previous_text) -> text
        self.min_chunk, self.max_chunk, self.silence = min_chunk, max_chunk, silence
        self.poll = poll
        self.committed = 0                # samples already transcribed
        self.texts: list[str] = []
        self.chunks = 0
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._loop, name="live-transcribe", daemon=True)

    def start(self) -> "LiveTranscriber":
        self._thread.start()
        return self

    def _loop(self) -> None:
        while not self._stop.wait(self.poll):
            try:
                self._step()
            except Exception:  # noqa: BLE001 - never break the recording; finish() redoes the rest
                log.exception("Live transcription step failed")

    def _step(self) -> None:
        with self._lock:
            if self._stop.is_set():
                return
            pending = self.recorder.audio_since(self.committed)
            cut = find_cut(pending, self.min_chunk, self.max_chunk, self.silence)
            if cut is None or cut <= 0:
                return
            chunk = pending[:cut]
            if float(frame_rms(chunk).max(initial=0.0)) >= self.silence:
                t0 = time.time()
                text = self.transcribe(chunk, " ".join(self.texts))
                self.chunks += 1
                log.info("Live chunk %d: %.1fs of audio in %.2fs", self.chunks, cut / RATE, time.time() - t0)
                if text:
                    self.texts.append(text)
            self.committed += cut

    def finish(self, audio: np.ndarray) -> str:
        """Call after the recording stopped, with the full audio. Transcribes what's left."""
        self._stop.set()
        with self._lock:  # waits for a chunk that is being transcribed right now
            tail = audio[self.committed:]
            if tail.size >= int(0.3 * RATE) and float(frame_rms(tail).max(initial=0.0)) >= self.silence:
                text = self.transcribe(tail, " ".join(self.texts))
                if text:
                    self.texts.append(text)
            return " ".join(t.strip() for t in self.texts if t.strip()).strip()

    def cancel(self) -> None:
        self._stop.set()
