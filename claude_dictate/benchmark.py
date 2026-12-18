"""Speed test: how long each step takes on this PC, old way vs new way.

    python -m claude_dictate --benchmark                 Claude paths (9 short Haiku requests)
    python -m claude_dictate --benchmark-audio FILE      Whisper: whole file vs live chunks

Also available as "Run speed test" in Settings > About.
"""

from __future__ import annotations

import copy
import statistics
import time
from typing import Any, Callable

from . import textclean
from .claude_formatter import format_with_claude, start_session

SAMPLE = ("então tipo eu queria saber se a reunião de amanhã ainda tá de pé né "
          "às três da tarde, quer dizer, às quatro")


def _median(values: list[float]) -> float:
    return statistics.median(values) if values else float("nan")


def benchmark_claude(cfg: dict[str, Any], runs: int = 3, warm_wait: float = 6.0,
                     out: Callable[[str], None] = print) -> dict[str, float]:
    prompt = (cfg.get("modes", {}).get("clean") or {}).get("prompt") or "Clean up the dictation."
    old = copy.deepcopy(cfg)
    old.update(claude_streaming=False, claude_safe_mode=False)
    new = copy.deepcopy(cfg)
    new.update(claude_streaming=True, claude_safe_mode=True)

    def time_call(conf, session=None) -> float:
        t0 = time.time()
        format_with_claude(SAMPLE, prompt, conf, session=session)
        return time.time() - t0

    results: dict[str, list[float]] = {"before (2.1: cold start, your full Claude Code setup)": [],
                                       "cold start, safe mode": [],
                                       "pre-warmed while you speak (2.2)": []}
    labels = list(results)
    for i in range(runs):
        out(f"Run {i + 1}/{runs}...")
        results[labels[0]].append(time_call(old))
        results[labels[1]].append(time_call(new))
        session = start_session(new, prompt)
        time.sleep(warm_wait)  # what the user would spend speaking
        results[labels[2]].append(time_call(new, session))

    t0 = time.time()
    for _ in range(1000):
        textclean.needs_claude(SAMPLE)
        textclean.light_clean(SAMPLE)
    smart_ms = (time.time() - t0)  # per call: /1000 s = ms

    medians = {k: _median(v) for k, v in results.items()}
    out("")
    out("Claude step (median of %d)" % runs)
    for k, v in medians.items():
        out(f"  {k:<58} {v:6.2f} s")
    out(f"  {'Smart Clean, when Claude is skipped':<58} {smart_ms:6.3f} ms")
    medians["smart_clean_ms"] = smart_ms
    return medians


def benchmark_whisper(cfg: dict[str, Any], path: str, out: Callable[[str], None] = print) -> dict[str, float]:
    """Compare transcribing a recording all at once (old) vs the live-chunk tail (new)."""
    import numpy as np

    from .live import find_cut
    from .transcriber import Transcriber

    tr = Transcriber(cfg)
    t0 = time.time()
    tr.load()
    out(f"Model {tr.model_name} on {tr.device}: loaded in {time.time() - t0:.1f}s")
    try:
        from faster_whisper import decode_audio

        audio = decode_audio(path, sampling_rate=16000).astype(np.float32)
    except Exception:  # noqa: BLE001 - e.g. an av version mismatch: plain WAV still works
        import wave

        from .recorder import resample

        with wave.open(path, "rb") as wf:
            pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32767
            audio = resample(pcm, wf.getframerate(), 16000)
    t0 = time.time()
    tr.transcribe(audio)
    whole = time.time() - t0
    # replay the recording as it would arrive, checking for pauses every half second
    committed, chunks = 0, 0
    min_s = float(cfg.get("stream_min_chunk_seconds", 6.0))
    max_s = float(cfg.get("stream_max_chunk_seconds", 25.0))
    for now in range(8000, audio.size + 1, 8000):
        cut = find_cut(audio[committed:now], min_s, max_s)
        if cut:
            committed += cut
            chunks += 1
    t0 = time.time()
    tr.transcribe(audio[committed:])
    tail = time.time() - t0
    out(f"Audio {audio.size / 16000:.1f}s: all at once after stopping {whole:.2f}s; "
        f"with live chunks ({chunks} done while speaking) only the tail is left: {tail:.2f}s")
    return {"whole": whole, "tail": tail, "chunks": chunks}


def claude_status_line(cfg: dict[str, Any]) -> str:
    from .claude_formatter import claude_status

    return claude_status(cfg)
