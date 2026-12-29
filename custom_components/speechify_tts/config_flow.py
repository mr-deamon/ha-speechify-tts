"""Config flow for the Speechify TTS integration."""
from __future__ import annotations

import hashlib
import logging
from typing import Any

import aiohttp
import probatio
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from . import const
from .api import SpeechifyApiError, SpeechifyClient
from .helpers import fetch_voice_select_options
from .options_flow import SpeechifyOptionsFlow

_LOGGER = logging.getLogger(__name__)

ENTRY_TITLE = "Speechify TTS"

USER_STEP_SCHEMA = probatio.Schema(
    {
        probatio.Required(const.CONF_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)

MODEL_OPTIONS = [SelectOptionDict(label=model, value=model) for model in const.MODELS]


async def _validate_token(session: aiohttp.ClientSession, token: str) -> str | None:
    """Validate a key and return the corresponding form error, if any."""
    try:
        await SpeechifyClient(session, token).list_voices(max_voices=1)
    except SpeechifyApiError as err:
        return "invalid_auth" if err.status == 401 else "cannot_connect"
    except (aiohttp.ClientError, TimeoutError):
        return "cannot_connect"
    return None


class SpeechifyConfigFlow(ConfigFlow, domain=const.DOMAIN):
    """Handle the Speechify TTS config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow for this entry."""
        return SpeechifyOptionsFlow()

    def __init__(self) -> None:
        """Initialize the flow."""
        self.token: str | None = None
        self.voice_options: list[dict] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter the API key; validate it live against the voices endpoint."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[const.CONF_TOKEN].strip()
            # Duplicate check first: same key -> same unique id -> abort
            # without spending an API call on it.
            await self.async_set_unique_id(
                hashlib.sha256(token.encode()).hexdigest()
            )
            self._abort_if_unique_id_configured()
            self.token = token

            session = async_get_clientsession(self.hass)
            if error := await _validate_token(session, token):
                errors = {"base": error}

            if not errors:
                try:
                    self.voice_options = await fetch_voice_select_options(session, token)
                except (SpeechifyApiError, aiohttp.ClientError, TimeoutError):
                    # Catalog unavailable: skip the defaults step entirely and
                    # let the user pick a voice later via the options flow.
                    _LOGGER.warning(
                        "Could not fetch the Speechify voice catalog while "
                        "setting up; the defaults step was skipped. Pick a "
                        "voice later in the integration options."
                    )
                    return self.async_create_entry(
                        title=ENTRY_TITLE, data={const.CONF_TOKEN: token}
                    )
                return await self.async_step_defaults()

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_STEP_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace the API key without losing voice settings or profiles."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[const.CONF_TOKEN].strip()
            unique_id = hashlib.sha256(token.encode()).hexdigest()
            entry = self._get_reconfigure_entry()
            existing = await self.async_set_unique_id(unique_id)
            if existing is not None and existing.entry_id != entry.entry_id:
                self._abort_if_unique_id_configured()
            if error := await _validate_token(async_get_clientsession(self.hass), token):
                errors = {"base": error}
            else:
                return self.async_update_reload_and_abort(
                    entry, unique_id=unique_id, data_updates={const.CONF_TOKEN: token}
                )
        return self.async_show_form(
            step_id="reconfigure", data_schema=USER_STEP_SCHEMA, errors=errors
        )

    def _defaults_schema(self) -> probatio.Schema:
        """Build the defaults-step schema from the fetched voice options."""
        return probatio.Schema(
            {
                probatio.Optional("set_defaults", default=True): BooleanSelector(),
                probatio.Optional("voice"): SelectSelector(
                    SelectSelectorConfig(options=self.voice_options)
                ),
                probatio.Optional(
                    "model", default=const.DEFAULT_MODEL
                ): SelectSelector(SelectSelectorConfig(options=MODEL_OPTIONS)),
                probatio.Optional("language"): TextSelector(),
            }
        )

    async def async_step_defaults(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optionally store default voice settings with the entry."""
        if user_input is not None:
            if not user_input.get("set_defaults", True):
                return self.async_create_entry(
                    title=ENTRY_TITLE, data={const.CONF_TOKEN: self.token}
                )
            voice = user_input.get("voice")
            if not voice:
                return self.async_show_form(
                    step_id="defaults",
                    data_schema=self._defaults_schema(),
                    errors={"base": "voice_required"},
                )
            data = {
                const.CONF_TOKEN: self.token,
                const.CONF_DEFAULT_VOICE_ID: voice,
                const.CONF_DEFAULT_MODEL: user_input.get("model")
                or const.DEFAULT_MODEL,
            }
            language = (user_input.get("language") or "").strip()
            if language:
                data[const.CONF_DEFAULT_LANGUAGE] = language
            return self.async_create_entry(title=ENTRY_TITLE, data=data)

        return self.async_show_form(
            step_id="defaults", data_schema=self._defaults_schema()
        )