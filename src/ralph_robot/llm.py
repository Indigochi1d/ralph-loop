"""Runtime LLM and speech-to-text, behind one small interface. LOCKED.

The provider is picked on the day from the environment, so nothing else changes when the key arrives:
  RALPH_LLM_PROVIDER = openai | anthropic | fake   (unset: no LLM; tuning/ must cope with llm=None)
  RALPH_LLM_MODEL    = the model id (required for openai/anthropic)
  OPENAI_API_KEY / ANTHROPIC_API_KEY
  RALPH_STT_PROVIDER = openai | fake               RALPH_STT_MODEL (openai), language is Korean
Plain HTTP (urllib), no SDKs, so nothing extra has to install on the robot's computer.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Sequence

import cv2
import numpy as np

from . import budget


class LLMError(RuntimeError):
    pass


def _jpeg_b64(image: np.ndarray, max_w: int = 768) -> str:
    h, w = image.shape[:2]
    if w > max_w:
        image = cv2.resize(image, (max_w, int(h * max_w / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise LLMError("JPEG encoding failed")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> dict:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    last: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 529):
                time.sleep(1.5 * (attempt + 1))
                continue
            raise LLMError(f"HTTP {e.code}: {e.read()[:300]!r}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
            time.sleep(1.0)
    raise LLMError(f"request failed: {last}")


class LLM:
    """complete(prompt, system, images, json_mode) -> text. Counts every call against the budget."""

    name = "base"

    def complete(
        self, prompt: str, system: str = "", images: Sequence[np.ndarray] = (), json_mode: bool = False
    ) -> str:
        budget.spend("llm")
        return self._complete(prompt, system, images, json_mode)

    def complete_json(self, prompt: str, system: str = "", images: Sequence[np.ndarray] = ()) -> dict:
        text = self.complete(prompt, system, images, json_mode=True).strip()
        if text.startswith("```"):
            text = text.strip("`")
            text = text[text.find("{") :]
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end < 0:
            raise LLMError(f"no JSON object in reply: {text[:200]!r}")
        return json.loads(text[start : end + 1])

    def _complete(self, prompt, system, images, json_mode) -> str:  # pragma: no cover
        raise NotImplementedError


class OpenAILLM(LLM):
    name = "openai"

    def __init__(self, model: str, api_key: str, timeout: float = 30.0):
        self.model, self.key, self.timeout = model, api_key, timeout

    def _complete(self, prompt, system, images, json_mode) -> str:
        content: list[dict] = [{"type": "text", "text": prompt}]
        for img in images:
            content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _jpeg_b64(img)}})
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
        body: dict = {"model": self.model, "messages": messages}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = _post(
            "https://api.openai.com/v1/chat/completions",
            {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            json.dumps(body).encode(),
            self.timeout,
        )
        return data["choices"][0]["message"]["content"] or ""


class AnthropicLLM(LLM):
    name = "anthropic"

    def __init__(self, model: str, api_key: str, timeout: float = 30.0):
        self.model, self.key, self.timeout = model, api_key, timeout

    def _complete(self, prompt, system, images, json_mode) -> str:
        content: list[dict] = [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _jpeg_b64(img)}}
            for img in images
        ]
        text = prompt + ("\n\nAnswer with one JSON object only." if json_mode else "")
        content.append({"type": "text", "text": text})
        body: dict = {"model": self.model, "max_tokens": 1024, "messages": [{"role": "user", "content": content}]}
        if system:
            body["system"] = system
        data = _post(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json.dumps(body).encode(),
            self.timeout,
        )
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


class FakeLLM(LLM):
    """For tests and the fake rehearsal: answers from a function, or echoes. No network."""

    name = "fake"

    def __init__(self, responder: Callable[[str, str, int, bool], str] | None = None):
        self.responder = responder
        self.calls: list[tuple[str, str, int]] = []

    def _complete(self, prompt, system, images, json_mode) -> str:
        self.calls.append((prompt, system, len(images)))
        if self.responder:
            return self.responder(prompt, system, len(images), json_mode)
        return "{}" if json_mode else ""


def llm_from_env() -> LLM | None:
    provider = os.environ.get("RALPH_LLM_PROVIDER", "").strip().lower()
    if not provider:
        return None
    if provider == "fake":
        return FakeLLM()
    model = os.environ.get("RALPH_LLM_MODEL", "").strip()
    if not model:
        raise LLMError("RALPH_LLM_MODEL is not set")
    if provider == "openai":
        return OpenAILLM(model, os.environ["OPENAI_API_KEY"])
    if provider == "anthropic":
        return AnthropicLLM(model, os.environ["ANTHROPIC_API_KEY"])
    raise LLMError(f"unknown RALPH_LLM_PROVIDER {provider!r}")


# ---------------------------------------------------------------- speech to text


def transcribe(wav_bytes: bytes) -> str:
    """Korean speech (a WAV file's bytes) to text, with the provider RALPH_STT_PROVIDER names."""
    provider = os.environ.get("RALPH_STT_PROVIDER", "").strip().lower()
    if provider == "fake":
        return os.environ.get("RALPH_STT_FAKE_TEXT", "")
    if provider != "openai":
        raise LLMError("RALPH_STT_PROVIDER must be openai or fake")
    model = os.environ.get("RALPH_STT_MODEL", "").strip()
    if not model:
        raise LLMError("RALPH_STT_MODEL is not set")
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (("model", model), ("language", "ko")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
        "Content-Type: audio/wav\r\n\r\n".encode()
        + wav_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    budget.spend("llm")
    data = _post(
        "https://api.openai.com/v1/audio/transcriptions",
        {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
        b"".join(parts),
        60.0,
    )
    return str(data.get("text", "")).strip()
