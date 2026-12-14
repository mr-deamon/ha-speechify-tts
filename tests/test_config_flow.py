"""Tests for the Speechify config flow."""
import hashlib

import aiohttp
import aresponses
import pytest
from homeassistant import config_entries
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.speechify_tts import const
from tests.support import json_response, voice_json, voices_page

TOKEN = "sk_test_token"


def _voices_body(count=1):
    return voices_page([voice_json(f"v{i}") for i in range(count)])


async def _start_flow(hass):
    return await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": config_entries.SOURCE_USER})


async def test_invalid_key_shows_error(aresponses, hass):
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response({"error": {"code": "unauthorized", "message": "nope"}},
                                 status=401))
    result = await _start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: TOKEN})
    assert result["type"] == "form"
    assert result["errors"] == {"base": "invalid_auth"}
    assert hass.config_entries.async_entries(const.DOMAIN) == []


async def test_valid_key_creates_entry_with_defaults(aresponses, hass):
    # The flow makes two /v1/voices calls (validation + catalog fetch).
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response(_voices_body()), repeat=aresponses.INFINITY)
    result = await _start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: TOKEN})
    assert result["type"] == "form" and result["step_id"] == "defaults"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={"set_defaults": True, "voice": "v0", "model": "simba-3.5",
                    "language": "de-DE"})
    assert result["type"] == "create_entry"
    entry = hass.config_entries.async_entries(const.DOMAIN)[0]
    assert entry.data[const.CONF_TOKEN] == TOKEN
    assert entry.data[const.CONF_DEFAULT_VOICE_ID] == "v0"
    assert entry.data[const.CONF_DEFAULT_MODEL] == "simba-3.5"
    assert entry.data[const.CONF_DEFAULT_LANGUAGE] == "de-DE"
    assert entry.unique_id == hashlib.sha256(TOKEN.encode()).hexdigest()


async def test_duplicate_key_rejected(aresponses, hass):
    # No mock registered: the unique-id check must abort before any HTTP call.
    dup = MockConfigEntry(domain=const.DOMAIN, title="Speechify TTS",
                          data={const.CONF_TOKEN: TOKEN},
                          unique_id=hashlib.sha256(TOKEN.encode()).hexdigest())
    dup.add_to_hass(hass)
    result = await _start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: TOKEN})
    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"


async def test_skip_defaults_creates_entry(aresponses, hass):
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response(_voices_body()), repeat=aresponses.INFINITY)
    result = await _start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: TOKEN})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={"set_defaults": False})
    assert result["type"] == "create_entry"
    entry = hass.config_entries.async_entries(const.DOMAIN)[0]
    assert const.CONF_DEFAULT_VOICE_ID not in entry.data


async def test_catalog_fetch_failure_still_creates_entry(aresponses, hass):
    # first /v1/voices call (validation) succeeds; second (defaults options) fails
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response(_voices_body()))
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   aresponses.Response(status=500, text="boom"))
    result = await _start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: TOKEN})
    assert result["type"] == "create_entry"  # defaults step skipped, entry created
    entry = hass.config_entries.async_entries(const.DOMAIN)[0]
    assert const.CONF_DEFAULT_VOICE_ID not in entry.data


async def test_cannot_connect_on_network_error(aresponses, hass):
    async def handler(request):
        raise aiohttp.ClientConnectionError("boom")

    aresponses.add("api.speechify.ai", "/v1/voices", "get", handler)
    result = await _start_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: TOKEN})
    assert result["type"] == "form"
    assert result["errors"] == {"base": "cannot_connect"}