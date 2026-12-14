"""Options flow for the Speechify TTS integration.

Manages the entry's default voice settings (stored in ``entry.data``) and
the voice profiles (stored in ``entry.options[profiles]``).
"""
from __future__ import annotations

import logging
from typing import Any

import aiohttp
import probatio
from homeassistant.config_entries import ConfigFlowResult, OptionsFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
)

from . import const
from .api import SpeechifyApiError
from .helpers import fetch_voice_select_options

_LOGGER = logging.getLogger(__name__)

MODEL_OPTIONS = [SelectOptionDict(label=model, value=model) for model in const.MODELS]

ACTION_OPTIONS = [
    SelectOptionDict(label="Edit default voice settings", value="edit_defaults"),
    SelectOptionDict(label="Add voice profile", value="add_profile"),
    SelectOptionDict(label="Edit voice profile", value="edit_profile"),
    SelectOptionDict(label="Delete voice profile", value="delete_profile"),
]


def _profile_dict(
    name: str,
    voice_id: str,
    model: str | None,
    language: str | None,
    text_normalization: bool,
    loudness_normalization: bool,
) -> dict:
    """Build the stored profile dict (key order per spec §10)."""
    profile: dict[str, Any] = {
        "name": name,
        "voice_id": voice_id,
        "model": model or const.DEFAULT_MODEL,
    }
    if language:
        profile["language"] = language
    profile["text_normalization"] = text_normalization
    profile["loudness_normalization"] = loudness_normalization
    return profile


class SpeechifyOptionsFlow(OptionsFlow):
    """Manage defaults and voice profiles for one Speechify entry."""

    def __init__(self) -> None:
        """Initialize the options flow."""
        self.voice_options: list[dict] = []
        self.editing_profile: dict | None = None
        self.deleting_name: str | None = None

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    async def _fetch_voice_options(
        self, include_voice_id: str | None = None
    ) -> bool:
        """Fill ``self.voice_options``; return False if the catalog is down."""
        try:
            self.voice_options = await fetch_voice_select_options(
                async_get_clientsession(self.hass),
                self.config_entry.data[const.CONF_TOKEN],
                include_voice_id=include_voice_id,
            )
        except (SpeechifyApiError, aiohttp.ClientError, TimeoutError):
            _LOGGER.warning("Could not fetch the Speechify voice catalog.")
            return False
        return True

    def _menu_schema(self) -> probatio.Schema:
        """Build the init-step action menu."""
        return probatio.Schema(
            {
                probatio.Required("action"): SelectSelector(
                    SelectSelectorConfig(options=ACTION_OPTIONS)
                )
            }
        )

    def _voice_settings_schema(self) -> probatio.Schema:
        """Voice/model/language/normalization fields shared by profile forms."""
        return probatio.Schema(
            {
                probatio.Required("voice"): SelectSelector(
                    SelectSelectorConfig(options=self.voice_options)
                ),
                probatio.Optional(
                    "model", default=const.DEFAULT_MODEL
                ): SelectSelector(SelectSelectorConfig(options=MODEL_OPTIONS)),
                probatio.Optional("language"): TextSelector(),
                probatio.Optional("text_normalization", default=True): BooleanSelector(),
                probatio.Optional("loudness_normalization", default=False): BooleanSelector(),
            }
        )

    def _profile_schema(self) -> probatio.Schema:
        """Add-profile form: name plus the shared voice-settings fields."""
        schema = probatio.Schema(
            {probatio.Required("name"): TextSelector()}
        )
        schema.schema.update(self._voice_settings_schema().schema)
        return schema

    # ------------------------------------------------------------------
    # steps
    # ------------------------------------------------------------------

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Menu: pick what to change."""
        if user_input is not None:
            action = user_input.get("action")
            if action == "edit_defaults":
                return await self.async_step_defaults()
            if action == "add_profile":
                return await self.async_step_add_profile()
            if action == "edit_profile":
                return await self.async_step_edit_profile()
            if action == "delete_profile":
                return await self.async_step_delete_profile()
        return self.async_show_form(
            step_id="init", data_schema=self._menu_schema()
        )

    async def async_step_defaults(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the entry defaults (stored in entry.data, not options)."""
        entry = self.config_entry
        if user_input is not None:
            data = dict(entry.data)
            data[const.CONF_DEFAULT_VOICE_ID] = user_input["voice"]
            data[const.CONF_DEFAULT_MODEL] = (
                user_input.get("model") or const.DEFAULT_MODEL
            )
            language = (user_input.get("language") or "").strip()
            if language:
                data[const.CONF_DEFAULT_LANGUAGE] = language
            else:
                data.pop(const.CONF_DEFAULT_LANGUAGE, None)
            self.hass.config_entries.async_update_entry(entry, data=data)
            return await self.async_step_init()

        if not self.voice_options and not await self._fetch_voice_options(
            entry.data.get(const.CONF_DEFAULT_VOICE_ID)
        ):
            return self.async_show_form(
                step_id="defaults",
                data_schema=self._voice_settings_schema(),
                errors={"base": "cannot_connect"},
            )
        return self.async_show_form(
            step_id="defaults",
            data_schema=self.add_suggested_values_to_schema(
                self._voice_settings_schema(),
                {
                    "voice": entry.data.get(const.CONF_DEFAULT_VOICE_ID),
                    "model": entry.data.get(const.CONF_DEFAULT_MODEL),
                    "language": entry.data.get(const.CONF_DEFAULT_LANGUAGE),
                },
            ),
        )

    async def async_step_add_profile(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create a new voice profile (appended to entry.options)."""
        entry = self.config_entry
        if user_input is not None:
            name = (user_input.get("name") or "").strip()
            profiles = list(entry.options.get(const.CONF_PROFILES, []))
            if not name:
                return self.async_show_form(
                    step_id="add_profile",
                    data_schema=self.add_suggested_values_to_schema(
                        self._profile_schema(), user_input
                    ),
                    errors={"name": "name_required"},
                )
            if any(p["name"] == name for p in profiles):
                return self.async_show_form(
                    step_id="add_profile",
                    data_schema=self.add_suggested_values_to_schema(
                        self._profile_schema(), user_input
                    ),
                    errors={"name": "duplicate"},
                )
            profiles.append(
                _profile_dict(
                    name,
                    user_input["voice"],
                    user_input.get("model"),
                    (user_input.get("language") or "").strip(),
                    bool(user_input.get("text_normalization", True)),
                    bool(user_input.get("loudness_normalization", False)),
                )
            )
            return self.async_create_entry(
                data={**entry.options, const.CONF_PROFILES: profiles}
            )

        if not self.voice_options and not await self._fetch_voice_options():
            return self.async_show_form(
                step_id="add_profile",
                data_schema=self._profile_schema(),
                errors={"base": "cannot_connect"},
            )
        return self.async_show_form(
            step_id="add_profile",
            data_schema=self.add_suggested_values_to_schema(
                self._profile_schema(), user_input
            ),
        )

    async def async_step_edit_profile(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick which profile to edit (by name; names are immutable)."""
        profiles = self.config_entry.options.get(const.CONF_PROFILES, [])
        if not profiles:
            return self.async_show_form(
                step_id="init",
                data_schema=self._menu_schema(),
                errors={"base": "no_profiles"},
            )
        if user_input is not None:
            self.editing_profile = next(
                p for p in profiles if p["name"] == user_input["profile"]
            )
            return await self.async_step_edit_form()
        return self.async_show_form(
            step_id="edit_profile",
            data_schema=probatio.Schema(
                {
                    probatio.Required("profile"): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(label=p["name"], value=p["name"])
                                for p in profiles
                            ]
                        )
                    )
                }
            ),
        )

    async def async_step_edit_form(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the selected profile in place (name cannot change)."""
        entry = self.config_entry
        profile = self.editing_profile
        if user_input is not None:
            profiles = [
                _profile_dict(
                    profile["name"],  # name stays the same
                    user_input["voice"],
                    user_input.get("model"),
                    (user_input.get("language") or "").strip(),
                    bool(user_input.get("text_normalization", True)),
                    bool(user_input.get("loudness_normalization", False)),
                )
                if p["name"] == profile["name"]
                else p
                for p in entry.options.get(const.CONF_PROFILES, [])
            ]
            return self.async_create_entry(
                data={**entry.options, const.CONF_PROFILES: profiles}
            )

        if not self.voice_options and not await self._fetch_voice_options(
            profile.get("voice_id")
        ):
            return self.async_show_form(
                step_id="edit_form",
                data_schema=self._voice_settings_schema(),
                errors={"base": "cannot_connect"},
            )
        return self.async_show_form(
            step_id="edit_form",
            data_schema=self.add_suggested_values_to_schema(
                self._voice_settings_schema(),
                {
                    "voice": profile.get("voice_id"),
                    "model": profile.get("model"),
                    "language": profile.get("language"),
                    "text_normalization": profile.get("text_normalization", True),
                    "loudness_normalization": profile.get(
                        "loudness_normalization", False
                    ),
                },
            ),
        )

    async def async_step_delete_profile(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick which profile to delete."""
        profiles = self.config_entry.options.get(const.CONF_PROFILES, [])
        if not profiles:
            return self.async_show_form(
                step_id="init",
                data_schema=self._menu_schema(),
                errors={"base": "no_profiles"},
            )
        if user_input is not None:
            self.deleting_name = user_input["profile"]
            return await self.async_step_delete_confirm()
        return self.async_show_form(
            step_id="delete_profile",
            data_schema=probatio.Schema(
                {
                    probatio.Required("profile"): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(label=p["name"], value=p["name"])
                                for p in profiles
                            ]
                        )
                    )
                }
            ),
        )

    async def async_step_delete_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the deletion; cancel returns to the menu."""
        if user_input is not None:
            if not user_input.get("confirm"):
                return await self.async_step_init()
            entry = self.config_entry
            profiles = [
                p
                for p in entry.options.get(const.CONF_PROFILES, [])
                if p["name"] != self.deleting_name
            ]
            return self.async_create_entry(
                data={**entry.options, const.CONF_PROFILES: profiles}
            )
        return self.async_show_form(
            step_id="delete_confirm",
            data_schema=probatio.Schema(
                {probatio.Required("confirm"): BooleanSelector()}
            ),
        )
