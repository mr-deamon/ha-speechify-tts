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


async def _start_reconfigure(hass, entry):
    return await hass.config_entries.flow.async_init(
        const.DOMAIN,
        context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )


@pytest.mark.parametrize("new_token", ["sk_new_token", TOKEN])
async def test_reconfigure_preserves_settings(hass, speechify_entry, aresponses, new_token):
    profiles = [{"name": "Favorite", "voice_id": "voice_1"}]
    hass.config_entries.async_update_entry(
        speechify_entry, options={const.CONF_PROFILES: profiles},
        unique_id=hashlib.sha256(TOKEN.encode()).hexdigest(),
    )

    def validate_key(request):
        assert request.headers["Authorization"] == f"Bearer {new_token}"
        return json_response(_voices_body())

    aresponses.add("api.speechify.ai", "/v1/voices", "get", validate_key)
    result = await _start_reconfigure(hass, speechify_entry)
    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: f" {new_token} "})
    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    assert speechify_entry.data == {
        const.CONF_TOKEN: new_token,
        const.CONF_DEFAULT_VOICE_ID: "voice_1",
        const.CONF_DEFAULT_MODEL: "simba-3.5",
    }
    assert speechify_entry.options[const.CONF_PROFILES] == profiles
    assert speechify_entry.unique_id == hashlib.sha256(new_token.encode()).hexdigest()


@pytest.mark.parametrize(("status", "error"), [(401, "invalid_auth"), (500, "cannot_connect")])
async def test_reconfigure_rejected_key_preserves_entry(
    hass, speechify_entry, aresponses, status, error
):
    profiles = [{"name": "Favorite", "voice_id": "voice_1"}]
    hass.config_entries.async_update_entry(
        speechify_entry, options={const.CONF_PROFILES: profiles}
    )
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   aresponses.Response(status=status, text="error"))
    result = await _start_reconfigure(hass, speechify_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: "sk_bad"})
    assert result["type"] == "form"
    assert result["errors"] == {"base": error}
    assert speechify_entry.data[const.CONF_TOKEN] == TOKEN
    assert speechify_entry.unique_id == "a" * 64
    assert speechify_entry.options[const.CONF_PROFILES] == profiles


async def test_reconfigure_rejects_another_entrys_key(hass, speechify_entry):
    other_token = "sk_other"
    other = MockConfigEntry(
        domain=const.DOMAIN, title="Other",
        data={const.CONF_TOKEN: other_token},
        unique_id=hashlib.sha256(other_token.encode()).hexdigest())
    other.add_to_hass(hass)
    result = await _start_reconfigure(hass, speechify_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: other_token})
    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    assert speechify_entry.data[const.CONF_TOKEN] == TOKEN
    assert other.data[const.CONF_TOKEN] == other_token


async def test_reconfigure_can_retry_after_rejected_key(hass, speechify_entry, aresponses):
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   aresponses.Response(status=401, text="error"))
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response(_voices_body()))
    result = await _start_reconfigure(hass, speechify_entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: "sk_retry"})
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={const.CONF_TOKEN: "sk_retry"})
    assert result["reason"] == "reconfigure_successful"
    assert speechify_entry.data[const.CONF_TOKEN] == "sk_retry"