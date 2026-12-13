"""Listens for one utterance on the microphone, with no button: speech starts when the level rises, ends after
a short silence. LOCKED. Needs `pip install sounddevice` (the [voice] extra) on the demo computer."""

from __future__ import annotations

import io
import time
import wave

import numpy as np

RATE = 16000


def to_wav(samples: np.ndarray, rate: int = RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.clip(samples * 32767, -32768, 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def listen_once(start_rms: float = 0.02, silence_s: float = 1.0, max_s: float = 10.0, wait_s: float = 3600.0) -> bytes | None:
    """The WAV bytes of the next utterance, or None if nobody spoke within wait_s."""
    import sounddevice as sd

    block = int(RATE * 0.05)
    chunks: list[np.ndarray] = []
    speaking, quiet_since, started = False, None, None
    deadline = time.monotonic() + wait_s
    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=block) as stream:
        while True:
            data, _ = stream.read(block)
            x = data[:, 0].copy()
            rms = float(np.sqrt(np.mean(x * x)))
            now = time.monotonic()
            if not speaking:
                if rms >= start_rms:
                    speaking, started, quiet_since = True, now, None
                    chunks.append(x)
                elif now > deadline:
                    return None
                continue
            chunks.append(x)
            if rms < start_rms * 0.6:
                quiet_since = quiet_since or now
                if now - quiet_since >= silence_s:
                    break
            else:
                quiet_since = None
            if started is not None and now - started >= max_s:
                break
    return to_wav(np.concatenate(chunks))
