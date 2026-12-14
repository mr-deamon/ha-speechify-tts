"""Shared fixtures and helpers for tests."""
import base64
import json

import aresponses

SPEECH_OK_BODY = {
    "audio_data": base64.b64encode(b"FAKE-MP3-BYTES").decode(),
    "audio_format": "mp3",
    "billable_characters_count": 12,
    "speech_marks": {"chunks": [], "end": 0, "end_time": 0.0, "start": 0,
                     "start_time": 0.0, "type": "word"},
}
ERROR_BODY = {
    "error": {"code": "unauthorized", "message": "Invalid API key."},
    "request_id": "req_123",
}


def json_response(data, status=200):
    """Build an aresponses response with a JSON body.

    aresponses 3.x passes the body straight to aiohttp's web.Response, which
    rejects dicts — serialize explicitly instead.
    """
    return aresponses.Response(
        text=json.dumps(data), status=status, content_type="application/json"
    )


def voice_json(vid="voice_1", name="Voice One", **over):
    base = {
        "id": vid,
        "display_name": name,
        "type": "shared",
        "locale": "en-US",
        "gender": "female",
        "models": [{"name": "simba-3.5", "languages": [{"locale": "en-US"}]}],
        "staff_pick_rank": 1,
        "tags": ["warm"],
        "preview_audio": None,
    }
    base.update(over)
    return base


def voices_page(voices, has_more=False, next_cursor=None):
    return {"voices": voices, "has_more": has_more, "next_cursor": next_cursor}
