"""The Speechify TTS integration."""
from __future__ import annotations

import dataclasses
import logging

import aiohttp
import probatio
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import const
from .api import (
    NETWORK_ERROR_MESSAGE,
    SpeechifyApiError,
    SpeechifyClient,
    api_error_message,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["tts"]

# Configured exclusively through the UI (config entries), never YAML.
CONFIG_SCHEMA = cv.config_entry_only_config_schema(const.DOMAIN)

SERVICE_LIST_VOICES = "list_voices"

LIST_VOICES_SCHEMA = probatio.Schema(
    {
        probatio.Optional("voice_type"): probatio.In(["shared", "personal"]),
        probatio.Optional("locale"): str,
        probatio.Optional("gender"): probatio.In(["male", "female", "not_specified"]),
        probatio.Optional("model"): probatio.In(list(const.MODELS)),
    }
)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the Speechify TTS component (registers the discovery service)."""

    async def handle_list_voices(call: ServiceCall) -> dict:
        """Return the voice catalog as plain dicts (response_variable-friendly)."""
        entries = hass.config_entries.async_entries(const.DOMAIN)
        if not entries:
            raise HomeAssistantError("No Speechify TTS entry configured")
        entry = entries[0]
        client = SpeechifyClient(
            async_get_clientsession(hass), entry.data[const.CONF_TOKEN]
        )
        try:
            voices = await client.list_voices(
                voice_type=call.data.get("voice_type"),
                locale=call.data.get("locale"),
                gender=call.data.get("gender"),
                model=call.data.get("model"),
            )
        except SpeechifyApiError as err:
            _LOGGER.debug(
                "Speechify API error (request_id=%s): %s", err.request_id, err
            )
            raise HomeAssistantError(api_error_message(err)) from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(NETWORK_ERROR_MESSAGE) from err
        return {"voices": [dataclasses.asdict(v) for v in voices]}

    hass.services.async_register(
        const.DOMAIN,
        SERVICE_LIST_VOICES,
        handle_list_voices,
        schema=LIST_VOICES_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Speechify TTS from a config entry."""
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
