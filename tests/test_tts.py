"""Tests for the Speechify TTS platform."""
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError

from custom_components.speechify_tts import const, tts
from tests.support import ERROR_BODY, SPEECH_OK_BODY, json_response

DEFAULTS = {
    const.CONF_DEFAULT_VOICE_ID: "v_default",
    const.CONF_DEFAULT_MODEL: "simba-3.0",
}
PROFILE = {"name": "Announcer", "voice_id": "v_profile", "model": "simba-3.5",
           "language": "de-DE", "text_normalization": True, "loudness_normalization": False}


def test_resolve_defaults_only():
    s = tts.resolve_speech_settings(DEFAULTS, [], None, None)
    assert s == {"voice_id": "v_default", "model": "simba-3.0", "language": None,
                 "text_normalization": True, "loudness_normalization": False}


def test_resolve_profile_overrides_defaults():
    s = tts.resolve_speech_settings(DEFAULTS, [PROFILE], None, {"voice_profile": "Announcer"})
    assert s["voice_id"] == "v_profile"
    assert s["model"] == "simba-3.5"
    assert s["language"] == "de-DE"


def test_resolve_call_options_over_profile():
    s = tts.resolve_speech_settings(DEFAULTS, [PROFILE], None,
                                    {"voice_profile": "Announcer", "voice_id": "v_call",
                                     "model": "simba-3.2"})
    assert s["voice_id"] == "v_call"
    assert s["model"] == "simba-3.2"


def test_resolve_false_option_beats_profile_true():
    s = tts.resolve_speech_settings(DEFAULTS, [PROFILE], None,
                                    {"voice_profile": "Announcer", "text_normalization": False})
    assert s["text_normalization"] is False


def test_resolve_missing_voice_raises():
    with pytest.raises(HomeAssistantError, match="default voice"):
        tts.resolve_speech_settings({}, [], None, None)


def test_unknown_profile_lists_available_names():
    with pytest.raises(HomeAssistantError) as exc:
        tts.resolve_speech_settings(DEFAULTS, [PROFILE], None, {"voice_profile": "nope"})
    assert "Announcer" in str(exc.value)


def test_resolve_language_falls_back_to_ha_language():
    s = tts.resolve_speech_settings(DEFAULTS, [], "de", None)
    assert s["language"] == "de"


async def test_async_speak_happy_path(aresponses, hass, speechify_entry):
    aresponses.add("api.speechify.ai", "/v1/audio/speech", "post",
                   json_response(SPEECH_OK_BODY))
    ext, data = await tts.async_speak(hass, speechify_entry, "Hi", None, None)
    # Extension must be dot-free ("mp3"): the TTS manager treats a differing
    # extension as "needs ffmpeg conversion" and fails on ".mp3" as input fmt.
    assert (ext, data) == ("mp3", b"FAKE-MP3-BYTES")


async def test_length_guard_boundary(aresponses, hass, speechify_entry):
    # exactly at the limit: proceeds to the API
    aresponses.add("api.speechify.ai", "/v1/audio/speech", "post",
                   json_response(SPEECH_OK_BODY))
    ext, _ = await tts.async_speak(hass, speechify_entry, "a" * 2000, None, None)
    assert ext == "mp3"


async def test_length_guard_over_limit_no_http(hass, speechify_entry):
    # NO aresponses mock registered: if the guard fails to block, the
    # unmocked request raises a different error and this test fails.
    with pytest.raises(HomeAssistantError, match="too long"):
        await tts.async_speak(hass, speechify_entry, "a" * 2001, None, None)


async def test_api_error_401_maps_to_clear_message(aresponses, hass, speechify_entry):
    aresponses.add("api.speechify.ai", "/v1/audio/speech", "post",
                   json_response(ERROR_BODY, status=401))
    await hass.config_entries.async_setup(speechify_entry.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(HomeAssistantError) as exc:
        await tts.async_speak(hass, speechify_entry, "Hi", None, None)
    msg = str(exc.value)
    assert "401" in msg and "unauthorized" in msg and "Invalid API key." in msg
    assert speechify_entry.state == ConfigEntryState.LOADED  # setup not torn down


async def test_retired_model_gets_suggestion(aresponses, hass, speechify_entry):
    body = {"error": {"code": "model_retired", "message": "Model retired."},
            "request_id": "r1"}
    aresponses.add("api.speechify.ai", "/v1/audio/speech", "post",
                   json_response(body, status=400))
    with pytest.raises(HomeAssistantError, match="simba-3.5"):
        await tts.async_speak(hass, speechify_entry, "Hi", None, None)


async def test_network_error_maps_to_clear_message(hass, speechify_entry, monkeypatch):
    # aresponses turns a raising handler into an HTTP 500, not a client-side
    # connection error — patch the client call to simulate a real network failure.
    import aiohttp

    from custom_components.speechify_tts.api import SpeechifyClient

    async def boom(self, *args, **kwargs):
        raise aiohttp.ClientConnectionError("boom")

    monkeypatch.setattr(SpeechifyClient, "speech", boom)
    with pytest.raises(HomeAssistantError, match="Could not reach"):
        await tts.async_speak(hass, speechify_entry, "Hi", None, None)


async def test_entity_registered_on_setup(hass, speechify_entry):
    await hass.config_entries.async_setup(speechify_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("tts.speechify_tts") is not None