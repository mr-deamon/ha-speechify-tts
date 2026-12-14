"""Speechify TTS platform: settings resolution and the speech entity.

HA 2026.x notes (verified against homeassistant 2026.10.4):
- The entity base class is ``TextToSpeechEntity`` (the old ``TTSEntity`` name
  is gone); ``tts.speak`` reaches us via the media-source path, where the
  TTS manager validates ``language`` against ``supported_languages`` and
  per-call ``options`` against ``supported_options`` before synthesis.
- Entities must therefore declare ``default_language`` and
  ``supported_languages`` (AttributeError at add-time otherwise) and list
  their custom option keys in ``supported_options``.
"""
from __future__ import annotations

import logging
from typing import Any, override

import aiohttp
from homeassistant.components.tts import TextToSpeechEntity, TtsAudioType
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import const
from .api import SpeechifyApiError, SpeechifyClient

_LOGGER = logging.getLogger(__name__)

# Per-call options accepted by tts.speak (validated by the TTS manager).
SPEECH_OPTIONS = (
    "voice_id",
    "model",
    "language",
    "voice_profile",
    "text_normalization",
    "loudness_normalization",
)


def _first_set(*values: Any) -> Any:
    """Return the first value that is neither None nor an empty string.

    ``False`` is a meaningful value (normalization flags) and is returned.
    """
    for value in values:
        if value is None or value == "":
            continue
        return value
    return None


def resolve_speech_settings(
    defaults: dict,
    profiles: list[dict],
    language: str | None,
    options: dict | None,
) -> dict:
    """Resolve speech settings; pure function, no I/O.

    Precedence per key: call ``options`` -> matching profile -> entry
    ``defaults`` -> (``language`` only) HA's ``language`` argument.

    Raises:
        HomeAssistantError: unknown ``voice_profile``, or no voice configured.
    """
    options = options or {}

    profile: dict | None = None
    profile_name = options.get("voice_profile")
    if profile_name:
        profile = next((p for p in profiles if p.get("name") == profile_name), None)
        if profile is None:
            names = ", ".join(p.get("name", "?") for p in profiles)
            raise HomeAssistantError(
                f"Unknown voice profile '{profile_name}'. "
                f"Available profiles: {names or 'none'}"
            )

    voice_id = _first_set(
        options.get("voice_id"),
        profile.get("voice_id") if profile else None,
        defaults.get(const.CONF_DEFAULT_VOICE_ID),
    )
    if not voice_id:
        raise HomeAssistantError(
            "No voice configured: set a default voice in the Speechify TTS "
            "integration options, or pass voice_id/voice_profile with tts.speak"
        )

    model = _first_set(
        options.get("model"),
        profile.get("model") if profile else None,
        defaults.get(const.CONF_DEFAULT_MODEL),
        const.DEFAULT_MODEL,
    )

    resolved_language = _first_set(
        options.get("language"),
        profile.get("language") if profile else None,
        defaults.get(const.CONF_DEFAULT_LANGUAGE),
        language,
    )

    return {
        "voice_id": voice_id,
        "model": model,
        "language": resolved_language,
        "text_normalization": _first_set(
            options.get("text_normalization"),
            profile.get("text_normalization") if profile else None,
            True,
        ),
        "loudness_normalization": _first_set(
            options.get("loudness_normalization"),
            profile.get("loudness_normalization") if profile else None,
            False,
        ),
    }


async def async_speak(
    hass: HomeAssistant,
    entry: ConfigEntry,
    message: str,
    language: str | None,
    options: dict | None,
) -> tuple[str, bytes]:
    """Synthesize speech: length guard -> resolve -> API call -> error mapping."""
    if len(message) > const.MAX_INPUT_CHARS:
        raise HomeAssistantError(
            f"Message too long for Speechify ({const.MAX_INPUT_CHARS} character limit): "
            f"got {len(message)}"
        )

    settings = resolve_speech_settings(
        entry.data,
        entry.options.get(const.CONF_PROFILES, []),
        language,
        options,
    )

    client = SpeechifyClient(
        async_get_clientsession(hass), entry.data[const.CONF_TOKEN]
    )
    try:
        audio = await client.speech(
            message,
            voice_id=settings["voice_id"],
            model=settings["model"],
            language=settings["language"],
            text_normalization=settings["text_normalization"],
            loudness_normalization=settings["loudness_normalization"],
        )
    except SpeechifyApiError as err:
        _LOGGER.debug("Speechify API error (request_id=%s): %s", err.request_id, err)
        msg = f"Speechify TTS error ({err.status} {err.code}): {err.message}"
        if err.code == "model_retired":
            msg += " — try model 'simba-3.5'"
        if err.status == 402:
            msg = f"Speechify plan or credits required: {msg}"
        raise HomeAssistantError(msg) from err
    except (aiohttp.ClientError, TimeoutError) as err:
        raise HomeAssistantError(
            "Could not reach the Speechify API — check network and try again"
        ) from err

    return audio.extension, audio.data


class SpeechifyTTSEntity(TextToSpeechEntity):
    """The Speechify TTS entity."""

    _attr_should_poll = False
    _attr_supported_options = list(SPEECH_OPTIONS)

    def __init__(self, entry: ConfigEntry) -> None:
        """Initialize the entity from a config entry."""
        self._entry = entry
        self._attr_name = entry.title
        self._attr_unique_id = entry.entry_id

    @property
    @override
    def default_language(self) -> str:
        """Return the configured default language (read at call time)."""
        return self._entry.data.get(const.CONF_DEFAULT_LANGUAGE) or "en-US"

    @property
    @override
    def supported_languages(self) -> list[str]:
        """Return the languages Speechify documents (see const)."""
        return list(const.SUPPORTED_LANGUAGES)

    @override
    async def async_get_tts_audio(
        self, message: str, language: str, options: dict[str, Any]
    ) -> TtsAudioType:
        """Load tts audio file from the engine."""
        return await async_speak(self.hass, self._entry, message, language, options)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Speechify TTS entity."""
    async_add_entities([SpeechifyTTSEntity(entry)])