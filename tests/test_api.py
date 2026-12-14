"""Tests for the Speechify API client."""
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.speechify_tts.api import (
    SpeechAudio,
    SpeechifyApiError,
    SpeechifyClient,
)
from tests.support import ERROR_BODY, SPEECH_OK_BODY, json_response


async def _make_client(hass, token="sk_test_token"):
    return SpeechifyClient(async_get_clientsession(hass), token)


async def test_speech_happy_path(aresponses, hass):
    aresponses.add(
        "api.speechify.ai", "/v1/audio/speech", "post",
        json_response(SPEECH_OK_BODY),
    )
    client = await _make_client(hass)
    result = await client.speech("Hello", voice_id="voice_1", model="simba-3.5")
    assert isinstance(result, SpeechAudio)
    assert result.data == b"FAKE-MP3-BYTES"
    assert result.extension == ".mp3"


async def test_speech_sends_expected_request(aresponses, hass):
    seen = {}

    async def handler(request):
        seen["auth"] = request.headers.get("Authorization")
        seen["body"] = await request.json()
        return json_response(SPEECH_OK_BODY)

    aresponses.add("api.speechify.ai", "/v1/audio/speech", "post", handler)
    client = await _make_client(hass)
    await client.speech("Hello", voice_id="voice_1", model="simba-3.5",
                        language="de-DE", text_normalization=False,
                        loudness_normalization=True)
    assert seen["auth"] == "Bearer sk_test_token"
    assert seen["body"]["input"] == "Hello"
    assert seen["body"]["voice_id"] == "voice_1"
    assert seen["body"]["model"] == "simba-3.5"
    assert seen["body"]["audio_format"] == "mp3"
    assert seen["body"]["language"] == "de-DE"
    assert seen["body"]["options"] == {
        "text_normalization": False,
        "loudness_normalization": True,
    }


async def test_speech_omits_language_when_unset(aresponses, hass):
    seen = {}

    async def handler(request):
        seen["body"] = await request.json()
        return json_response(SPEECH_OK_BODY)

    aresponses.add("api.speechify.ai", "/v1/audio/speech", "post", handler)
    client = await _make_client(hass)
    await client.speech("Hello", voice_id="voice_1", model="simba-3.5")
    assert "language" not in seen["body"]


async def test_speech_error_envelope_raises_typed_error(aresponses, hass):
    aresponses.add(
        "api.speechify.ai", "/v1/audio/speech", "post",
        json_response(ERROR_BODY, status=401),
    )
    client = await _make_client(hass)
    with pytest.raises(SpeechifyApiError) as exc:
        await client.speech("Hello", voice_id="voice_1", model="simba-3.5")
    assert exc.value.code == "unauthorized"
    assert exc.value.status == 401
    assert exc.value.request_id == "req_123"
    assert "Invalid API key." in exc.value.message


async def test_speech_validation_fields_appended(aresponses, hass):
    body = {
        "error": {
            "code": "validation_failed",
            "message": "Request validation failed.",
            "fields": {"input": "Too long"},
        },
        "request_id": "req_456",
    }
    aresponses.add(
        "api.speechify.ai", "/v1/audio/speech", "post",
        json_response(body, status=400),
    )
    client = await _make_client(hass)
    with pytest.raises(SpeechifyApiError) as exc:
        await client.speech("Hello", voice_id="voice_1", model="simba-3.5")
    assert exc.value.code == "validation_failed"
    assert "input: Too long" in exc.value.message


async def test_speech_non_json_error_body(aresponses, hass):
    aresponses.add(
        "api.speechify.ai", "/v1/audio/speech", "post",
        aresponses.Response(text="gateway blew up", status=502),
    )
    client = await _make_client(hass)
    with pytest.raises(SpeechifyApiError) as exc:
        await client.speech("Hello", voice_id="voice_1", model="simba-3.5")
    assert exc.value.status == 502
