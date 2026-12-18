"""Local speech-to-text with faster-whisper (the same Whisper family superwhisper uses)."""

from __future__ import annotations

import glob
import importlib.util
import logging
import os
import sys
import threading
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

GPU_ERROR_HINTS = ("cublas", "cudnn", "cuda", "cufft", "nvrtc", "gpu")


def add_nvidia_dll_dirs() -> list[str]:
    """Make the CUDA DLLs from the pip wheels (nvidia-cublas-cu12, nvidia-cudnn-cu12) loadable.

    On Windows these wheels put DLLs in site-packages/nvidia/<lib>/bin, which is not on the
    DLL search path. ctranslate2 loads cuBLAS/cuDNN lazily, so this must run before the
    first GPU transcription.
    """
    added: list[str] = []
    try:
        spec = importlib.util.find_spec("nvidia")
    except (ImportError, ValueError):
        spec = None
    if spec is None or not spec.submodule_search_locations:
        return added
    for root in spec.submodule_search_locations:
        for bin_dir in glob.glob(os.path.join(root, "*", "bin")) + glob.glob(os.path.join(root, "*", "lib")):
            if not os.path.isdir(bin_dir) or bin_dir in added:
                continue
            if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(bin_dir)
                except OSError:
                    continue
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
            added.append(bin_dir)
    if added:
        log.info("Added NVIDIA library dirs: %s", added)
    return added


def is_gpu_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return any(h in msg for h in GPU_ERROR_HINTS)


def _pick_device(device: str, compute_type: str) -> tuple[str, str]:
    if device == "auto":
        try:
            import ctranslate2

            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"
    if compute_type == "auto":
        compute_type = "float16" if device == "cuda" else "int8"
    return device, compute_type


GPU_MODEL, CPU_MODEL = "large-v3-turbo", "small"
# Fewer temperature fallbacks than faster-whisper's default six: on noise or silence each
# retry re-decodes the whole window, which is how a 4-minute recording once took 30 s.
TEMPERATURES = (0.0, 0.2, 0.4)


def resolve_model(name: str, device: str) -> str:
    """'auto' = Large v3 Turbo on an NVIDIA GPU (accurate, fast there), Small on the CPU."""
    if name == "auto":
        return GPU_MODEL if device == "cuda" else CPU_MODEL
    return name


def _open_model(name: str, device: str, compute: str):
    """Load from the local cache without touching the network; download only if missing."""
    from faster_whisper import WhisperModel

    try:
        from faster_whisper.utils import download_model

        path = download_model(name, local_files_only=True)
        return WhisperModel(path, device=device, compute_type=compute)
    except Exception as exc:  # noqa: BLE001 - not cached yet (or an old faster-whisper)
        log.info("Model %s not in the local cache (%s); downloading", name, type(exc).__name__)
    return WhisperModel(name, device=device, compute_type=compute)


def decode_file(path, sampling_rate: int = 16000):
    """Audio file -> 16 kHz mono float32. faster-whisper 1.2.1 passes `metadata_errors` to
    av.open(), which PyAV 19 removed; existing installs may have PyAV 19, so decode it here then."""
    import numpy as np
    from faster_whisper.audio import decode_audio

    try:
        return decode_audio(str(path), sampling_rate=sampling_rate)
    except TypeError as exc:
        if "metadata_errors" not in str(exc):
            raise
    import av

    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=sampling_rate)
    chunks = []
    with av.open(str(path), mode="r") as container:
        for frame in container.decode(audio=0):
            chunks += [f.to_ndarray() for f in resampler.resample(frame)]
        chunks += [f.to_ndarray() for f in resampler.resample(None)]
    if not chunks:
        return np.zeros(0, np.float32)
    return np.concatenate(chunks, axis=1).reshape(-1).astype(np.float32) / 32768.0


class Transcriber:
    def __init__(self, cfg: dict[str, Any], on_fallback=None):
        self.cfg = cfg
        self.model = None
        self.device = None
        self.model_name = None          # the concrete model loaded (after resolving "auto")
        self.loaded_key: tuple | None = None
        self.on_fallback = on_fallback  # callback(message) when GPU fails and CPU is used
        self._batched = None
        self._lock = threading.RLock()

    def _key(self) -> tuple:
        return (self.cfg["whisper_model"], self.cfg["whisper_device"], self.cfg["whisper_compute_type"])

    def _load_cpu(self, name: str) -> None:
        name = CPU_MODEL if self.cfg.get("whisper_model") == "auto" else name
        self.model = _open_model(name, "cpu", "int8")
        self.device = "cpu"
        self.model_name = name
        self._batched = None

    def load(self) -> None:
        with self._lock:
            add_nvidia_dll_dirs()
            device, compute = _pick_device(self.cfg["whisper_device"], self.cfg["whisper_compute_type"])
            name = resolve_model(self.cfg["whisper_model"], device)
            candidates = [name]
            if self.cfg["whisper_model"] == "auto" and name != CPU_MODEL:
                candidates.append(CPU_MODEL)  # e.g. not enough GPU memory for Turbo
            self._batched = None
            last_exc: BaseException | None = None
            for candidate in candidates:
                log.info("Loading Whisper model %s on %s (%s)...", candidate, device, compute)
                try:
                    self.model = _open_model(candidate, device, compute)
                    self.device, self.model_name = device, candidate
                    if device == "cuda":
                        self._gpu_smoke_test()
                    last_exc = None
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if device == "cpu":
                        raise
                    if is_gpu_error(exc):
                        break  # CUDA itself is broken: no point trying a smaller model on it
            if last_exc is not None:
                self._fallback(name, last_exc)
            self.loaded_key = self._key()
            log.info("Whisper model %s ready on %s", self.model_name, self.device)

    def _gpu_smoke_test(self) -> None:
        # cuBLAS/cuDNN are only loaded on the first real inference; fail fast here instead of
        # on the user's first dictation.
        segments, _ = self.model.transcribe(np.zeros(16000, dtype=np.float32), language="en", vad_filter=False)
        list(segments)

    def _fallback(self, name: str, exc: BaseException) -> None:
        msg = f"GPU unavailable ({str(exc)[:120]}). Using CPU instead."
        log.warning(msg)
        self._load_cpu(name)
        if self.on_fallback:
            self.on_fallback(msg)

    def ensure_loaded(self) -> None:
        if self.model is None or self.loaded_key != self._key():
            self.load()

    def _batched_pipeline(self):
        if self._batched is None:
            from faster_whisper import BatchedInferencePipeline

            self._batched = BatchedInferencePipeline(model=self.model)
        return self._batched

    def _use_batched(self, audio) -> bool:
        limit = float(self.cfg.get("long_audio_batched_seconds", 60) or 0)
        if limit <= 0:
            return False
        if isinstance(audio, np.ndarray):
            return audio.size / 16000.0 > limit
        return True  # files: usually long

    def _run(self, audio, language, task, initial_prompt, on_segment=None):
        common = dict(language=language, task=task, beam_size=self.cfg.get("beam_size", 5),
                      initial_prompt=initial_prompt)
        segments = info = None
        if self._use_batched(audio):
            try:
                segments, info = self._batched_pipeline().transcribe(
                    audio, batch_size=8 if self.device == "cuda" else 4, vad_filter=True, **common)
            except Exception as exc:  # noqa: BLE001
                if is_gpu_error(exc):
                    raise
                log.warning("Batched transcription unavailable (%s); using the normal path", exc)
                segments = None
        if segments is None:
            segments, info = self.model.transcribe(
                audio, vad_filter=self.cfg.get("vad_filter", True), condition_on_previous_text=False,
                temperature=list(TEMPERATURES), **common)
        out = []
        for seg in segments:
            out.append(seg)
            if on_segment:
                on_segment(seg)
        return out, info

    def transcribe(self, audio, language: str | None = "__cfg__", translate: bool = False, on_segment=None,
                   previous_text: str = "") -> str:
        """Transcribe a numpy array (16 kHz mono float32) or a file path.
        `previous_text`: what was said just before (chunked transcription), for continuity."""
        with self._lock:
            self.ensure_loaded()
            if language == "__cfg__":
                language = self.cfg.get("language") or None
            vocab = self.cfg.get("vocabulary") or []
            parts = [", ".join(vocab)] if vocab else []
            if previous_text:
                parts.append(previous_text[-200:])
            prompt = " ".join(parts) or None
            task = "translate" if translate else "transcribe"
            if isinstance(audio, (str, os.PathLike)):
                audio = decode_file(audio)
            try:
                segments, info = self._run(audio, language, task, prompt, on_segment)
            except Exception as exc:
                if self.device == "cpu" or not is_gpu_error(exc):
                    raise
                self._fallback(self.cfg["whisper_model"], exc)
                segments, info = self._run(audio, language, task, prompt, on_segment)
            text = " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
            log.info("Transcribed (%s, %.1fs): %r", info.language, info.duration, text[:200])
            return text
