"""Tests for the Speechify API client."""
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.speechify_tts.api import (
    SpeechAudio,
    SpeechifyApiError,
    SpeechifyClient,
    Voice,
)
from tests.support import (
    ERROR_BODY,
    SPEECH_OK_BODY,
    json_response,
    voice_json,
    voices_page,
)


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
    # No leading dot: the HA TTS manager compares this against its preferred
    # format ("mp3") and runs ffmpeg conversion when they differ.
    assert result.extension == "mp3"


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


async def test_list_voices_parses_fields(aresponses, hass):
    aresponses.add(
        "api.speechify.ai", "/v1/voices", "get",
        json_response(voices_page([voice_json()])),
    )
    client = await _make_client(hass)
    voices = await client.list_voices()
    assert len(voices) == 1
    v = voices[0]
    assert isinstance(v, Voice)
    assert v.id == "voice_1"
    assert v.display_name == "Voice One"
    assert v.models == ["simba-3.5"]
    assert v.staff_pick_rank == 1
    assert v.tags == ["warm"]


async def test_list_voices_short_page_with_has_more_continues(aresponses, hass):
    calls = {"n": 0}

    async def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            # short page (1 < limit 200) but has_more is true
            return json_response(
                voices_page([voice_json("v1")], has_more=True, next_cursor="c2"))
        assert request.query.get("cursor") == "c2"
        return json_response(
            voices_page([voice_json("v2", "Voice Two")], has_more=False))

    aresponses.add("api.speechify.ai", "/v1/voices", "get", handler,
                   repeat=aresponses.INFINITY)
    client = await _make_client(hass)
    voices = await client.list_voices()
    assert [v.id for v in voices] == ["v1", "v2"]
    assert calls["n"] == 2


async def test_list_voices_max_voices_stops_early(aresponses, hass):
    calls = {"n": 0}

    async def handler(request):
        calls["n"] += 1
        return json_response(
            voices_page([voice_json(f"v{i}") for i in range(5)],
                        has_more=True, next_cursor="c2"))

    aresponses.add("api.speechify.ai", "/v1/voices", "get", handler)
    client = await _make_client(hass)
    voices = await client.list_voices(max_voices=3)
    assert len(voices) == 3
    assert calls["n"] == 1  # no second page requested


async def test_list_voices_passes_filters(aresponses, hass):
    seen = {}

    async def handler(request):
        seen["query"] = dict(request.query)
        return json_response(voices_page([]))

    aresponses.add("api.speechify.ai", "/v1/voices", "get", handler)
    client = await _make_client(hass)
    await client.list_voices(voice_type="personal", locale="de", gender="male",
                             model="simba-3.5")
    assert seen["query"] == {
        "limit": "200", "type": "personal", "locale": "de",
        "gender": "male", "model": "simba-3.5",
    }


async def test_list_voices_error_raises(aresponses, hass):
    aresponses.add(
        "api.speechify.ai", "/v1/voices", "get",
        json_response(ERROR_BODY, status=401),
    )
    client = await _make_client(hass)
    with pytest.raises(SpeechifyApiError):
        await client.list_voices()
