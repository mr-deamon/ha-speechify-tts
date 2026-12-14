"""Tests for the list_voices service."""
import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component

from custom_components.speechify_tts import const
from tests.support import json_response, voice_json, voices_page


async def _mock_voices(aresponses, count=2):
    seen = {}

    async def handler(request):
        seen["query"] = dict(request.query)
        return json_response(
            voices_page([voice_json(f"v{i}") for i in range(count)]))

    aresponses.add("api.speechify.ai", "/v1/voices", "get", handler)
    return seen


async def test_list_voices_service_returns_voices(aresponses, hass, speechify_entry):
    await _mock_voices(aresponses)
    await hass.config_entries.async_setup(speechify_entry.entry_id)
    await hass.async_block_till_done()
    response = await hass.services.async_call(
        const.DOMAIN, "list_voices", {}, blocking=True, return_response=True)
    assert [v["id"] for v in response["voices"]] == ["v0", "v1"]
    assert response["voices"][0]["display_name"] == "Voice One"


async def test_list_voices_passes_filters(aresponses, hass, speechify_entry):
    seen = await _mock_voices(aresponses)
    await hass.config_entries.async_setup(speechify_entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        const.DOMAIN, "list_voices",
        {"voice_type": "personal", "locale": "de", "gender": "female",
         "model": "simba-3.5"},
        blocking=True, return_response=True)
    assert seen["query"]["type"] == "personal"
    assert seen["query"]["locale"] == "de"
    assert seen["query"]["gender"] == "female"
    assert seen["query"]["model"] == "simba-3.5"


async def test_list_voices_no_entry_raises(hass):
    # With zero entries the component is not loaded automatically; set it up
    # explicitly to reach the handler's no-entry guard.
    assert await async_setup_component(hass, const.DOMAIN, {})
    with pytest.raises(HomeAssistantError, match="No Speechify TTS entry"):
        await hass.services.async_call(
            const.DOMAIN, "list_voices", {}, blocking=True, return_response=True)
