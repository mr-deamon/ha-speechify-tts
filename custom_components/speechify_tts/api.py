"""Thin async client for the Speechify Build API.

API versioning note (docs check 2026-12-14): raw HTTP callers authenticate
with ``Authorization: Bearer <key>`` only — no version header is required;
"dated versioning" refers to the API's own evolution and workspace pins,
not something the client sends.
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass

import aiohttp

from . import const


class SpeechifyApiError(Exception):
    """A non-2xx response from the Speechify API."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int,
        request_id: str | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status = status
        self.request_id = request_id
        super().__init__(f"({status} {code}): {message}")


def api_error_message(err: "SpeechifyApiError") -> str:
    """Map a SpeechifyApiError to the user-facing message shown by HA.

    Shared by the TTS platform and the list_voices service so both surface
    the same copy (e.g. the model_retired hint and the 402 credits prefix).
    """
    msg = f"Speechify TTS error ({err.status} {err.code}): {err.message}"
    if err.code == "model_retired":
        msg += " — try model 'simba-3.5'"
    if err.status == 402:
        msg = f"Speechify plan or credits required: {msg}"
    return msg


NETWORK_ERROR_MESSAGE = "Could not reach the Speechify API — check network and try again"


@dataclass(frozen=True)
class SpeechAudio:
    """Synthesized audio: file extension (e.g. ``mp3``, no leading dot) and bytes.

    The extension is returned dot-free because the HA TTS manager compares it
    against its preferred format and triggers an ffmpeg conversion whenever
    the two differ — ``".mp3"`` vs ``"mp3"`` would wrongly force conversion.
    """

    extension: str
    data: bytes


@dataclass(frozen=True)
class Voice:
    """A voice from the Speechify voice catalog."""

    id: str
    display_name: str
    type: str
    locale: str
    gender: str
    models: list[str]  # model names, flattened from models[].name
    staff_pick_rank: int | None
    tags: list[str]
    preview_audio: str | None

    @classmethod
    def from_dict(cls, raw: dict) -> "Voice":
        """Build from an API voice object; unknown keys ignored."""
        return cls(
            id=raw["id"],
            display_name=raw["display_name"],
            type=raw["type"],
            locale=raw["locale"],
            gender=raw["gender"],
            models=[m["name"] for m in raw.get("models", [])],
            staff_pick_rank=raw.get("staff_pick_rank"),
            tags=raw.get("tags") or [],
            preview_audio=raw.get("preview_audio"),
        )


class SpeechifyClient:
    """Client for the endpoints this integration needs."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        base_url: str = const.API_BASE_URL,
    ) -> None:
        self._session = session
        self._token = token
        self._base_url = base_url

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    async def _raise_for_error(self, resp: aiohttp.ClientResponse) -> None:
        """Raise SpeechifyApiError from a non-2xx response body."""
        try:
            text = await resp.text()
            payload = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            raise SpeechifyApiError(
                "unknown", f"HTTP {resp.status}", resp.status, None
            ) from None
        if not isinstance(payload, dict):
            raise SpeechifyApiError(
                "unknown", f"HTTP {resp.status}", resp.status, None
            ) from None
        err = payload.get("error") or {}
        if not isinstance(err, dict):
            err = {}
        code = err.get("code", "unknown")
        message = err.get("message", f"HTTP {resp.status}")
        fields = err.get("fields")
        if isinstance(fields, dict) and fields:
            message += "; " + "; ".join(f"{k}: {v}" for k, v in fields.items())
        request_id = payload.get("request_id")
        raise SpeechifyApiError(code, message, resp.status, request_id)

    async def speech(
        self,
        text: str,
        voice_id: str,
        model: str,
        audio_format: str = "mp3",
        language: str | None = None,
        text_normalization: bool = True,
        loudness_normalization: bool = False,
    ) -> SpeechAudio:
        """Synthesize speech; returns the decoded audio file."""
        payload: dict = {
            "input": text,
            "voice_id": voice_id,
            "model": model,
            "audio_format": audio_format,
            "options": {
                "text_normalization": text_normalization,
                "loudness_normalization": loudness_normalization,
            },
        }
        if language:
            payload["language"] = language
        timeout = aiohttp.ClientTimeout(total=const.SPEECH_TIMEOUT_SECONDS)
        async with self._session.post(
            self._base_url + const.SPEECH_ENDPOINT,
            json=payload,
            headers=self._headers(),
            timeout=timeout,
        ) as resp:
            if resp.status != 200:
                await self._raise_for_error(resp)
            data = await resp.json()
            if not isinstance(data, dict) or "audio_data" not in data:
                raise SpeechifyApiError(
                    "unknown", "Malformed synthesis response", resp.status, None
                )
            return SpeechAudio(
                data.get("audio_format", audio_format),
                base64.b64decode(data["audio_data"]),
            )

    async def list_voices(
        self,
        voice_type: str | None = None,
        locale: str | None = None,
        gender: str | None = None,
        model: str | None = None,
        max_voices: int | None = None,
    ) -> list[Voice]:
        """List voices, following pagination until exhausted or max_voices reached."""
        params: dict[str, str] = {"limit": "200"}
        if voice_type is not None:
            params["type"] = voice_type
        if locale is not None:
            params["locale"] = locale
        if gender is not None:
            params["gender"] = gender
        if model is not None:
            params["model"] = model

        voices: list[Voice] = []
        while True:
            timeout = aiohttp.ClientTimeout(total=const.VOICES_TIMEOUT_SECONDS)
            async with self._session.get(
                self._base_url + const.VOICES_ENDPOINT,
                params=params,
                headers=self._headers(),
                timeout=timeout,
            ) as resp:
                if resp.status != 200:
                    await self._raise_for_error(resp)
                data = await resp.json()

            voices.extend(Voice.from_dict(v) for v in data.get("voices", []))

            if max_voices is not None and len(voices) >= max_voices:
                return voices[:max_voices]
            # A short page is NOT the end — only has_more/next_cursor decide.
            if not data.get("has_more"):
                return voices
            cursor = data.get("next_cursor")
            if not cursor:
                # Safety stop: server says more but gives no cursor.
                return voices
            params["cursor"] = cursor
