"""Tests for the Speechify options flow."""
import aresponses
import pytest
from homeassistant import config_entries

from custom_components.speechify_tts import const
from tests.support import json_response, voice_json, voices_page

CATALOG = voices_page([voice_json("v0"), voice_json("v1", "Voice Two")])


async def _start_options(hass, entry):
    return await hass.config_entries.options.async_init(
        entry.entry_id, context={"source": config_entries.SOURCE_USER})


async def _submit(hass, result, user_input):
    # Options flows live under their own manager (hass.config_entries.options);
    # the shared hass.config_entries.flow manager only knows config flows.
    return await hass.config_entries.options.async_configure(
        result["flow_id"], user_input=user_input)


async def test_menu_lists_four_actions(hass, speechify_entry):
    result = await _start_options(hass, speechify_entry)
    assert result["type"] == "form"
    schema = result["data_schema"]
    marker = next(k for k in schema.schema if k.schema == "action")
    selector = schema.schema[marker]
    values = [o["value"] for o in selector.config["options"]]
    assert values == ["edit_defaults", "add_profile", "edit_profile", "delete_profile"]


async def test_add_profile_flow(hass, speechify_entry, aresponses):
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response(CATALOG), repeat=aresponses.INFINITY)
    result = await _start_options(hass, speechify_entry)
    result = await _submit(hass, result, {"action": "add_profile"})
    assert result["type"] == "form" and result["step_id"] == "add_profile"
    result = await _submit(hass, result,
                           {"name": "P", "voice": "v0", "model": "simba-3.5"})
    assert result["type"] == "create_entry"
    assert speechify_entry.options[const.CONF_PROFILES] == [
        {"name": "P", "voice_id": "v0", "model": "simba-3.5",
         "text_normalization": True, "loudness_normalization": False}]


async def test_add_duplicate_name_rejected(hass, speechify_entry, aresponses):
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response(CATALOG), repeat=aresponses.INFINITY)
    result = await _start_options(hass, speechify_entry)
    result = await _submit(hass, result, {"action": "add_profile"})
    result = await _submit(hass, result,
                           {"name": "P", "voice": "v0", "model": "simba-3.5"})
    assert result["type"] == "create_entry"

    # second flow, same name -> field error
    result = await _start_options(hass, speechify_entry)
    result = await _submit(hass, result, {"action": "add_profile"})
    result = await _submit(hass, result,
                           {"name": "P", "voice": "v1", "model": "simba-3.5"})
    assert result["type"] == "form"
    assert result["errors"] == {"name": "duplicate"}


async def test_edit_profile_flow(hass, speechify_entry, aresponses):
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response(CATALOG), repeat=aresponses.INFINITY)
    hass.config_entries.async_update_entry(speechify_entry, options={
        const.CONF_PROFILES: [
            {"name": "P", "voice_id": "v0", "model": "simba-3.5",
             "text_normalization": True, "loudness_normalization": False}]})

    result = await _start_options(hass, speechify_entry)
    result = await _submit(hass, result, {"action": "edit_profile"})
    assert result["step_id"] == "edit_profile"
    result = await _submit(hass, result, {"profile": "P"})
    assert result["step_id"] == "edit_form"
    result = await _submit(hass, result,
                           {"voice": "v1", "model": "simba-3.5",
                            "text_normalization": True,
                            "loudness_normalization": False})
    assert result["type"] == "create_entry"
    profiles = speechify_entry.options[const.CONF_PROFILES]
    assert len(profiles) == 1
    assert profiles[0]["voice_id"] == "v1"
    assert profiles[0]["name"] == "P"  # name immutable


async def test_delete_profile_flow(hass, speechify_entry):
    hass.config_entries.async_update_entry(speechify_entry, options={
        const.CONF_PROFILES: [
            {"name": "P", "voice_id": "v0", "model": "simba-3.5",
             "text_normalization": True, "loudness_normalization": False}]})

    result = await _start_options(hass, speechify_entry)
    result = await _submit(hass, result, {"action": "delete_profile"})
    assert result["step_id"] == "delete_profile"
    result = await _submit(hass, result, {"profile": "P"})
    assert result["step_id"] == "delete_confirm"
    result = await _submit(hass, result, {"confirm": True})
    assert result["type"] == "create_entry"
    assert speechify_entry.options.get(const.CONF_PROFILES, []) == []


async def test_edit_defaults_updates_entry_data(hass, speechify_entry, aresponses):
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response(CATALOG), repeat=aresponses.INFINITY)
    result = await _start_options(hass, speechify_entry)
    result = await _submit(hass, result, {"action": "edit_defaults"})
    assert result["step_id"] == "defaults"
    result = await _submit(hass, result,
                           {"voice": "v1", "model": "simba-3.2", "language": "de-DE"})
    assert result["step_id"] == "init"  # back to the menu
    assert speechify_entry.data[const.CONF_DEFAULT_VOICE_ID] == "v1"
    assert speechify_entry.data[const.CONF_DEFAULT_MODEL] == "simba-3.2"
    assert speechify_entry.data[const.CONF_DEFAULT_LANGUAGE] == "de-DE"
    assert speechify_entry.data[const.CONF_TOKEN] == "sk_test_token"
    assert speechify_entry.options == {}  # untouched