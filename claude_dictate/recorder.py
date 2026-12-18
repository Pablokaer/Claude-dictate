"""Microphone capture with sounddevice. Returns mono float32 audio at 16 kHz."""

from __future__ import annotations

import logging
import threading

import numpy as np

log = logging.getLogger(__name__)

TARGET_RATE = 16000


def resample(audio: np.ndarray, src_rate: int, dst_rate: int = TARGET_RATE) -> np.ndarray:
    if src_rate == dst_rate or audio.size == 0:
        return audio.astype(np.float32)
    duration = audio.shape[0] / src_rate
    n_out = int(round(duration * dst_rate))
    x_old = np.linspace(0.0, duration, num=audio.shape[0], endpoint=False)
    x_new = np.linspace(0.0, duration, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


class Recorder:
    """Records into one growing 16 kHz buffer that can be read while recording continues
    (for transcribing in chunks) and tracks when voice was last heard (for auto-stop)."""

    def __init__(self, sample_rate: int = TARGET_RATE, device=None, silence_threshold: float = 0.01):
        self.sample_rate = sample_rate
        self.device = device
        self.silence_threshold = silence_threshold
        self._stream = None
        self._rate = sample_rate
        self._lock = threading.Lock()
        self._buf = np.zeros(0, dtype=np.float32)
        self._n = 0
        self._last_voice = 0
        self.heard_voice = False
        self.level = 0.0  # 0..1 loudness of the latest audio block, for the overlay meter

    @property
    def recording(self) -> bool:
        return self._stream is not None

    @property
    def samples(self) -> int:
        """Number of 16 kHz samples recorded so far."""
        return self._n

    def _reset(self) -> None:
        with self._lock:
            self._buf = np.empty(TARGET_RATE * 30, dtype=np.float32)
            self._n = 0
            self._last_voice = 0
            self.heard_voice = False

    def _append(self, block: np.ndarray) -> None:
        rms = float(np.sqrt(np.mean(block * block))) if block.size else 0.0
        self.level = min(1.0, rms * 12.0)
        with self._lock:
            end = self._n + block.size
            if end > self._buf.size:
                grown = np.empty(max(end, self._buf.size * 2), dtype=np.float32)
                grown[: self._n] = self._buf[: self._n]
                self._buf = grown
            self._buf[self._n:end] = block
            self._n = end
            if rms >= self.silence_threshold:
                self._last_voice = end
                self.heard_voice = True

    def _callback(self, indata, frames, time_info, status):  # noqa: ARG002
        if status:
            log.debug("Audio status: %s", status)
        block = indata[:, 0].astype(np.float32, copy=True)
        if self._rate != TARGET_RATE:
            block = resample(block, self._rate, TARGET_RATE)
        self._append(block)

    def start(self) -> None:
        import sounddevice as sd

        self._reset()
        try:
            self._rate = self.sample_rate
            self._stream = sd.InputStream(
                samplerate=self._rate, channels=1, dtype="float32",
                device=self.device, callback=self._callback,
            )
        except Exception:  # device does not support 16 kHz: use its native rate and resample
            info = sd.query_devices(self.device, "input")
            self._rate = int(info["default_samplerate"])
            log.info("Falling back to device rate %s Hz", self._rate)
            self._stream = sd.InputStream(
                samplerate=self._rate, channels=1, dtype="float32",
                device=self.device, callback=self._callback,
            )
        self._stream.start()

    def stop(self) -> np.ndarray:
        stream, self._stream = self._stream, None
        self.level = 0.0
        if stream is not None:
            stream.stop()
            stream.close()
        with self._lock:
            audio = self._buf[: self._n].copy()
            self._buf = np.zeros(0, dtype=np.float32)
            self._n = 0
        return audio

    def audio_since(self, start: int) -> np.ndarray:
        """Copy of the audio from sample `start` up to now (recording continues)."""
        with self._lock:
            return self._buf[start: self._n].copy()

    def seconds_since_voice(self) -> float:
        with self._lock:
            return (self._n - self._last_voice) / float(TARGET_RATE)

    def elapsed_seconds(self) -> float:
        return self._n / float(TARGET_RATE)


def list_input_devices() -> list[tuple[int, str]]:
    import sounddevice as sd

    out = []
    for idx, dev in enumerate(sd.query_devices()):
        if dev.get("max_input_channels", 0) > 0:
            api = sd.query_hostapis(dev["hostapi"])["name"]
            out.append((idx, f"{dev['name']} ({api})"))
    return out
