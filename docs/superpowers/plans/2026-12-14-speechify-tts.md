# Speechify TTS — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Home Assistant custom integration (`speechify_tts`) that speaks via the Speechify Build API, with UI-managed voice profiles, a voice-discovery service, and per-call options.

**Architecture:** Thin hand-rolled `aiohttp` client over two REST endpoints (`POST /v1/audio/speech`, `GET /v1/voices`); HA config entry + config flow (key + defaults), options flow (defaults + named voice profiles), TTS platform entity resolving settings with precedence *defaults < profile < call options*, and one domain service `speechify_tts.list_voices`.

**Tech Stack:** Python 3, Home Assistant (dev/test via `pytest-homeassistant-custom-component`), aiohttp (HA core dep), pytest + `pytest-homeassistant-custom-component` + `aresponses`.

**Spec:** `docs/superpowers/specs/2026-12-14-speechify-tts-design.md`

## Global Constraints

- Domain `speechify_tts`; default entity `tts.speechify_tts`; integration title "Speechify TTS".
- Minimum HA `2025.1.0` (in `hacs.json`). User runs container HA, latest 2026.x.
- Models: `simba-3.5` (default), `simba-3.2`, `simba-3.0`. Never send `simba-english`/`simba-multilingual` (retired).
- Always send `audio_format: "mp3"` explicitly (API default is `wav` and may change).
- Reject messages > 2,000 characters client-side, before any HTTP call.
- No runtime dependencies beyond HA core: `manifest.json` `requirements: []`; aiohttp comes from HA.
- User-facing error copy: status + `error.code` + `error.message` only; `request_id` to debug log only.
- UI strings English only, in BOTH `strings.json` and `translations/en.json`.
- Settings precedence: entry defaults < profile < call options.
- License MIT.
- Every task: run `.venv/bin/pytest` (green) before committing; commit after each task.
- Dev venv lives at `.venv/` (created in Task 1); all test commands use `.venv/bin/pytest`.

## Review Focus

Failure modes the spec implies but no single task owns end-to-end — each is pinned by a named test in the owning task:

1. **Key revoked after setup (401 mid-flight):** `tts.speak` must raise a clear `HomeAssistantError` mentioning the API key, and HA setup must NOT tear down or crash → pinned by `test_api_error_401_maps_to_clear_message` (Task 4).
2. **Length boundary:** exactly 2,000 chars proceeds to the API; 2,001 chars is rejected without any HTTP call → pinned by `test_length_guard_boundary` (Task 4).
3. **Pagination quirk:** API returns a short page with `has_more=true` — client must keep following `next_cursor`, not stop early → pinned by `test_list_voices_short_page_with_has_more_continues` (Task 3).
4. **Empty/failed catalog at setup:** if the voice catalog can't be fetched during config-flow step 2, the entry is still created (no defaults) instead of setup failing → pinned by `test_catalog_fetch_failure_still_creates_entry` (Task 5).
5. **Unknown profile name:** `options: {voice_profile: "nope"}` must error listing available profile names, never a raw `KeyError` → pinned by `test_unknown_profile_lists_available_names` (Task 4).

## File Structure

```
speechifyai-tts/
├── custom_components/speechify_tts/
│   ├── __init__.py        # domain setup: service registration; entry setup: forward tts platform
│   ├── api.py             # SpeechifyClient, SpeechifyApiError, Voice, SpeechAudio (only module that does HTTP)
│   ├── config_flow.py     # step user (key, live-validated) → step defaults (skippable)
│   ├── options_flow.py    # menu: edit defaults / add / edit / delete profiles
│   ├── tts.py             # SpeechifyTTSEntity + pure resolve_speech_settings()
│   ├── helpers.py         # fetch_voice_select_options() shared by config & options flows
│   ├── const.py           # domain, endpoints, config keys, model ids, limits, timeouts
│   ├── manifest.json
│   ├── services.yaml
│   ├── strings.json
│   └── translations/en.json
├── tests/
│   ├── conftest.py        # PHCC plugin, auto enable_custom_integrations, speechify_entry fixture
│   ├── test_harness.py    # Task 1 smoke: toolchain works
│   ├── test_api.py
│   ├── test_tts.py
│   ├── test_config_flow.py
│   ├── test_options_flow.py
│   └── test_services.py
├── scripts/live_smoke.py
├── docs/superpowers/{specs,plans}/
├── hacs.json, README.md, LICENSE, pyproject.toml, .gitignore
```

Dependency direction: flows/tts/services → `api.py` → nothing project-internal. `helpers.py` → `api.py`. Only `api.py` imports aiohttp/base64 for I/O; `const.py` stays dependency-free.

**Note vs spec:** spec §4.1 listed no `helpers.py`; it is added because both config-flow step 2 and the options-flow profile forms need the identical "catalog → SelectSelector options" logic (cap 500, staff-picks-first sort, current-voice inclusion). Small DRY addition.

---

### Task 1: Project scaffolding & test harness

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `tests/conftest.py`, `tests/test_harness.py`, `custom_components/speechify_tts/__init__.py`, `custom_components/speechify_tts/const.py`, `custom_components/speechify_tts/manifest.json`

**Interfaces:**
- Produces (used by all later tasks):
  - `const.py`: `DOMAIN = "speechify_tts"`, `API_BASE_URL = "https://api.speechify.ai"`, `SPEECH_ENDPOINT = "/v1/audio/speech"`, `VOICES_ENDPOINT = "/v1/voices"`, `CONF_TOKEN = "token"`, `CONF_DEFAULT_VOICE_ID = "default_voice_id"`, `CONF_DEFAULT_MODEL = "default_model"`, `CONF_DEFAULT_LANGUAGE = "default_language"`, `CONF_PROFILES = "profiles"`, `DEFAULT_MODEL = "simba-3.5"`, `MODELS = ("simba-3.5", "simba-3.2", "simba-3.0")`, `MAX_INPUT_CHARS = 2000`, `SPEECH_TIMEOUT_SECONDS = 60`, `VOICES_TIMEOUT_SECONDS = 15`
  - `__init__.py`: `async def async_setup(hass, config) -> bool` returning `True` (service registration added in Task 7); `async def async_setup_entry(hass, entry)` returning `True` (platform forwarding added in Task 4); `async def async_unload_entry(hass, entry)` returning `True`.
  - Tests conftest: `pytest_plugins = "pytest_homeassistant_custom_component"`, autouse `auto_enable_custom_integrations` fixture, and `speechify_entry` fixture (below).

- [ ] **Step 1: Create venv + install dev deps**

```bash
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install pytest pytest-asyncio aresponses pytest-homeassistant-custom-component
```

If `pip show homeassistant` afterwards reports nothing installed, add `homeassistant` to the install (the PHCC version must match its bundled HA — keep whatever pip resolved). Record the installed `homeassistant` and `pytest-homeassistant-custom-component` versions in `pyproject.toml` dev-deps comments.

- [ ] **Step 2: Write `pyproject.toml` and `.gitignore`**

`pyproject.toml`:

```toml
[project]
name = "speechify-tts"
version = "0.1.0"
description = "Speechify TTS custom integration for Home Assistant"
requires-python = ">=3.12"

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

`.gitignore`: `__pycache__/`, `*.py[cod]`, `.pytest_cache/`, `.venv/`, `smoke_test.mp3`, `*.egg-info/`, `.coverage/`

- [ ] **Step 3: Write `tests/conftest.py`**

```python
"""Test fixtures for the Speechify TTS integration."""
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components for every test."""


@pytest.fixture
def speechify_entry(hass):
    """A configured entry (token + defaults), registered but not yet set up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Speechify TTS",
        data={
            CONF_TOKEN: "sk_test_token",
            CONF_DEFAULT_VOICE_ID: "voice_1",
            CONF_DEFAULT_MODEL: "simba-3.5",
        },
        unique_id="a" * 64,
    )
    entry.add_to_hass(hass)
    return entry
```

(with `from custom_components.speechify_tts.const import ...` imports)

- [ ] **Step 4: Write the failing harness smoke test**

`tests/test_harness.py`:

```python
"""Smoke test: the HA test harness itself works."""
from custom_components.speechify_tts import const


async def test_harness_runs(hass, enable_custom_integrations):
    assert hass is not None


def test_constants():
    assert const.DOMAIN == "speechify_tts"
    assert const.DEFAULT_MODEL == "simba-3.5"
    assert const.MODELS == ("simba-3.5", "simba-3.2", "simba-3.0")
    assert const.MAX_INPUT_CHARS == 2000
```

- [ ] **Step 5: Write minimal `__init__.py`, `const.py`, `manifest.json`**

`const.py` exactly per the Interfaces block above (plain assignments, no imports).

`__init__.py`:

```python
"""The Speechify TTS integration."""
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the Speechify TTS component."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Speechify TTS from a config entry."""
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return True
```

`manifest.json`:

```json
{
  "domain": "speechify_tts",
  "name": "Speechify TTS",
  "version": "0.1.0",
  "config_flow": true,
  "integration_type": "service",
  "iot_class": "cloud_polling",
  "requirements": [],
  "codeowners": []
}
```

- [ ] **Step 6: Run tests**

Run: `.venv/bin/pytest -v`
Expected: 2 tests PASS.

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "chore: scaffold project, test harness, and constants"
```

---

### Task 2: API client — synthesis + error handling

**Files:**
- Create: `custom_components/speechify_tts/api.py`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: `const.API_BASE_URL`, `const.SPEECH_ENDPOINT`, `const.SPEECH_TIMEOUT_SECONDS` (Task 1).
- Produces (used by Tasks 4–7):
  - `SpeechifyApiError(Exception)` with attrs `code: str`, `message: str`, `status: int`, `request_id: str | None`
  - `SpeechAudio` frozen dataclass: `extension: str`, `data: bytes`
  - `SpeechifyClient(session: aiohttp.ClientSession, token: str, base_url: str = const.API_BASE_URL)` with
    `async def speech(self, text: str, voice_id: str, model: str, audio_format: str = "mp3", language: str | None = None, text_normalization: bool = True, loudness_normalization: bool = False) -> SpeechAudio`
  - Request details: header `Authorization: Bearer <token>`; JSON body `{"input", "voice_id", "model", "audio_format", "options": {"text_normalization", "loudness_normalization"}}` plus `"language"` only when set; `aiohttp.ClientTimeout(total=const.SPEECH_TIMEOUT_SECONDS)`; response `audio_data` is base64 → return `SpeechAudio("." + audio_format_from_response_or_mp3, decoded_bytes)`.
  - Non-2xx → parse JSON error envelope `{"error": {"code", "message", "fields"?}, "request_id"?}` and raise `SpeechifyApiError`; if `fields` present, append `"; " + "; ".join(f"{k}: {v}")` to `message`. Non-JSON/non-2xx-body → `SpeechifyApiError("unknown", f"HTTP {status}", status, None)`.

- [ ] **Step 1: Write the failing tests**

Create `tests/support.py` (shared response bodies/helpers for all test modules):

```python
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
```

`tests/test_api.py`:

```python
"""Tests for the Speechify API client."""
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.speechify_tts.api import SpeechAudio, SpeechifyApiError, SpeechifyClient
from tests.support import ERROR_BODY, SPEECH_OK_BODY, json_response


async def _make_client(hass, token="sk_test_token"):
    return SpeechifyClient(async_get_clientsession(hass), token)
```

(If `from tests.support import ...` fails under pytest's import mode, add an empty `tests/__init__.py` or import via `from support import ...` — whichever the installed pytest config accepts; keep one style across all test modules.)

Test bodies (assertions are the contract; write them against `aresponses` exactly as specified):

```python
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
    assert seen["body"]["options"] == {"text_normalization": False, "loudness_normalization": True}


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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_api.py -v`
Expected: FAIL / ERROR — `custom_components.speechify_tts.api` does not exist.

- [ ] **Step 3: Verify the API-versioning question (spec open item 15.2)**

Fetch `https://docs.speechify.ai/build/api-reference/get-started/introduction.md`. Determine whether requests must carry a version header/param or defaults apply. If a header is required, add it to the client's headers and add one assertion to `test_speech_sends_expected_request`. Record the finding as a comment at the top of `api.py`.

- [ ] **Step 4: Implement `api.py`**

```python
"""Thin async client for the Speechify Build API."""
```

- `SpeechifyApiError(Exception)`: `__init__(self, code, message, status, request_id=None)`; set attrs; `super().__init__(f"({status} {code}): {message}")`.
- `SpeechAudio`: `@dataclass(frozen=True)` with `extension: str`, `data: bytes`.
- `SpeechifyClient`: store `_session`, `_token`, `_base_url`. Private helpers:
  - `_headers()` → `{"Authorization": f"Bearer {self._token}"}`
  - `async _raise_for_error(self, resp)` → read body text; `json.loads` in try/except; build `SpeechifyApiError` per the envelope rules (fields appended as `"; key: value"` joined); non-JSON → `SpeechifyApiError("unknown", f"HTTP {resp.status}", resp.status, None)`.
- `speech(...)`: build payload per Interfaces; `async with self._session.post(self._base_url + const.SPEECH_ENDPOINT, json=payload, headers=self._headers(), timeout=aiohttp.ClientTimeout(total=const.SPEECH_TIMEOUT_SECONDS)) as resp:` — on non-2xx call `_raise_for_error`; else parse JSON, check `"audio_data" in payload`, return `SpeechAudio("." + payload.get("audio_format", "mp3"), base64.b64decode(payload["audio_data"]))`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_api.py -v`
Expected: 6 PASS.

- [ ] **Step 6: Commit**

```bash
git add custom_components/speechify_tts/api.py tests/test_api.py
git commit -m "feat: Speechify API client with synthesis and typed errors"
```

---

### Task 3: API client — voice listing with pagination

**Files:**
- Modify: `custom_components/speechify_tts/api.py`
- Test: `tests/test_api.py` (append)

**Interfaces:**
- Consumes: `SpeechifyClient` internals, `const.VOICES_ENDPOINT`, `const.VOICES_TIMEOUT_SECONDS` (Task 2).
- Produces (used by Tasks 5–7):
  - `Voice` frozen dataclass: `id: str`, `display_name: str`, `type: str`, `locale: str`, `gender: str`, `models: list[str]` (model *names* only, flattened from `models[].name`), `staff_pick_rank: int | None`, `tags: list[str]`, `preview_audio: str | None`
  - `Voice.from_dict(raw: dict) -> Voice` (unknown keys ignored; missing optional keys → defaults)
  - `SpeechifyClient.list_voices(self, voice_type: str | None = None, locale: str | None = None, gender: str | None = None, model: str | None = None, max_voices: int | None = None) -> list[Voice]`
  - Pagination: page size `limit=200`; follow `next_cursor` while `has_more` is true (a short page is NOT the end — the docs say so explicitly); stop early once `len(voices) >= max_voices` and truncate to `max_voices`; safety-stop if `has_more` is true but `next_cursor` is null. Query params only set when non-None.

- [ ] **Step 1: Write the failing tests**

Add to `tests/support.py`:

```python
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
```

Append to `tests/test_api.py` (imports: `Voice` from api, `voice_json`/`voices_page` from support):

```python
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
        return json_response(voices_page([voice_json("v2", "Voice Two")], has_more=False))

    aresponses.add("api.speechify.ai", "/v1/voices", "get", handler,
                   repeat=aresponses.INFINITY)  # route is consumed after one hit by default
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
    await client.list_voices(voice_type="personal", locale="de", gender="male", model="simba-3.5")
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_api.py -v`
Expected: new tests FAIL with `AttributeError`/`ImportError` on `list_voices`/`Voice`; existing 6 still PASS.

- [ ] **Step 3: Implement `Voice` + `list_voices` in `api.py`**

- `Voice` frozen dataclass with `from_dict` classmethod: read required keys `id`, `display_name`, `type`, `locale`, `gender`; `models` → `[m["name"] for m in raw.get("models", [])]`; `staff_pick_rank` (default None), `tags` (default `[]`), `preview_audio` (default None).
- `list_voices(...)`: build params `{"limit": 200}` + non-None filters mapped to API names (`voice_type` → `type`); loop: GET with `timeout=aiohttp.ClientTimeout(total=const.VOICES_TIMEOUT_SECONDS)`; non-2xx → `_raise_for_error`; extend voices via `Voice.from_dict`; early-return/truncate on `max_voices`; stop when `not has_more` or `next_cursor` falsy; otherwise set `params["cursor"] = next_cursor` and continue.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_api.py -v`
Expected: 11 PASS.

- [ ] **Step 5: Commit**

```bash
git add custom_components/speechify_tts/api.py tests/test_api.py
git commit -m "feat: voice listing with pagination and filters"
```

---

### Task 4: TTS platform — settings resolution, speech entity, error mapping

**Files:**
- Modify: `custom_components/speechify_tts/__init__.py` (forward `tts` platform in `async_setup_entry`; unload platforms in `async_unload_entry`)
- Create: `custom_components/speechify_tts/tts.py`
- Test: `tests/test_tts.py`

**Interfaces:**
- Consumes: `SpeechifyClient.speech`, `SpeechifyApiError`, `const.*` (Tasks 1–2).
- Produces (used by Tasks 5–9 implicitly via setup; tests call directly):
  - `resolve_speech_settings(defaults: dict, profiles: list[dict], language: str | None, options: dict | None) -> dict` — **pure function**, raises `HomeAssistantError`. Returns `{"voice_id", "model", "language", "text_normalization", "loudness_normalization"}`.
  - `async def async_speak(hass, entry, message: str, language: str | None, options: dict | None) -> tuple[str, bytes]` — full pipeline: length guard → resolve → `client.speech` → error mapping.
  - `class SpeechifyTTSEntity(TTSEntity)` — thin adapter: `__init__(self, entry: ConfigEntry)`, `name` property returns `entry.title`, `async_get_tts_audio(message, language, options)` delegates to `async_speak(self.hass, self._entry, ...)`.
  - Platform hook in `tts.py`: `async def async_setup_entry(hass, entry, async_add_entities)` adding one `SpeechifyTTSEntity(entry)`.
  - `__init__.py`: `async_setup_entry` → `await hass.config_entries.async_forward_entry_setups(entry, ["tts"])`; `async_unload_entry` → `await hass.config_entries.async_unload_platforms(entry, ["tts"])`.

**Resolution rules (exact):**

- Field precedence per key: call `options` → matching profile → entry `defaults` → (language only) HA `language` argument → built-in fallback.
- `voice_profile` in options: find profile by `name`; not found → `HomeAssistantError` listing available names (`f"Unknown voice profile '{name}'. Available profiles: {names}"`; `"none"` when list empty).
- `voice_id`: first non-empty of options/profile/`defaults[CONF_DEFAULT_VOICE_ID]`; if none → `HomeAssistantError("No voice configured: set a default voice ... or pass voice_id/voice_profile")`.
- `model`: first non-empty of options/profile/`defaults[CONF_DEFAULT_MODEL]`/`const.DEFAULT_MODEL`.
- `language`: first non-None of options/profile/`defaults[CONF_DEFAULT_LANGUAGE]`/HA `language` argument (may end up `None`).
- `text_normalization`: first **non-None** of options/profile/`True` (use an `_first_set(*vals)` helper — `False` must NOT fall through to the default).
- `loudness_normalization`: first non-None of options/profile/`False`.

**Error mapping in `async_speak`** (`SpeechifyApiError` → `HomeAssistantError`, `_LOGGER.debug` the `request_id`):

- Base copy: `f"Speechify TTS error ({err.status} {err.code}): {err.message}"`.
- Special cases appended: `code == "model_retired"` → append `" — try model 'simba-3.5'"`; `status == 402` → prefix `"Speechify plan or credits required: "`.
- **Network layer:** also catch `aiohttp.ClientError` and `TimeoutError` → `HomeAssistantError("Could not reach the Speechify API — check network and try again")` (spec §11 "network/timeout" row).
- Length guard: `len(message) > const.MAX_INPUT_CHARS` → `HomeAssistantError(f"Message too long for Speechify ({const.MAX_INPUT_CHARS} character limit): got {len(message)}")`, raised **before** any HTTP call.

- [ ] **Step 1: Write the failing tests**

`tests/test_tts.py`:

```python
"""Tests for the Speechify TTS platform."""
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError

from custom_components.speechify_tts import const, tts
from tests.support import ERROR_BODY, SPEECH_OK_BODY, json_response

DEFAULTS = {const.CONF_DEFAULT_VOICE_ID: "v_default", const.CONF_DEFAULT_MODEL: "simba-3.0"}
PROFILE = {"name": "Announcer", "voice_id": "v_profile", "model": "simba-3.5",
           "language": "de-DE", "text_normalization": True, "loudness_normalization": False}
```

Resolver tests (pure function, no hass needed):

```python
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
```

Pipeline tests (via `async_speak` with `hass` + `speechify_entry` fixtures):

```python
async def test_async_speak_happy_path(aresponses, hass, speechify_entry):
    aresponses.add("api.speechify.ai", "/v1/audio/speech", "post",
                   json_response(SPEECH_OK_BODY))
    ext, data = await tts.async_speak(hass, speechify_entry, "Hi", None, None)
    assert (ext, data) == (".mp3", b"FAKE-MP3-BYTES")
async def test_length_guard_boundary(aresponses, hass, speechify_entry):
    # exactly at the limit: proceeds to the API
    aresponses.add("api.speechify.ai", "/v1/audio/speech", "post",
                   json_response(SPEECH_OK_BODY))
    ext, _ = await tts.async_speak(hass, speechify_entry, "a" * 2000, None, None)
    assert ext == ".mp3"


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
    body = {"error": {"code": "model_retired", "message": "Model retired."}, "request_id": "r1"}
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_tts.py -v`
Expected: FAIL — `custom_components.speechify_tts.tts` does not exist.

- [ ] **Step 3: Implement `tts.py` + update `__init__.py`**

- `tts.py`: module logger `_LOGGER = logging.getLogger(__name__)`; `_first_set(*values)` helper; `resolve_speech_settings` per the exact rules above; `async_speak` per the pipeline + error mapping above (client built per call: `SpeechifyClient(async_get_clientsession(hass), entry.data[const.CONF_TOKEN])`); `SpeechifyTTSEntity` reading `self._entry.data` / `self._entry.options.get(const.CONF_PROFILES, [])` **at call time** (options-flow changes apply without restart); platform `async_setup_entry`.
- Import check: `from homeassistant.components.tts import TTSEntity` and the `async_get_tts_audio(self, message, language, options)` signature must match the installed HA version — adapt if PHCC's HA differs.
- `__init__.py`: forwarding per the Interfaces block.

**Adaptations applied (HA 2026.10.4, 2026-12-14):**

1. Base class is `TextToSpeechEntity` (`TTSEntity` is gone). `tts.speak` reaches
   the entity via the media-source path, where the TTS manager's
   `process_options` validates `language` against `supported_languages` and
   per-call `options` against `supported_options` — so the entity declares
   `_attr_supported_options` (our six keys) and overrides the
   `default_language`/`supported_languages` properties (read from entry data
   at call time; required at add-time or HA raises AttributeError).
2. `const.SUPPORTED_LANGUAGES`: the 48 simba-3.5 codes + staff-pick locales
   from docs.speechify.ai/docs/language-support (fetched 2026-12-14). The
   page also resolves spec open item 15.1: `language` accepts bare ISO 639-1
   **and** regional forms ("pt", "pt-BR", "pt-PT" all valid); codes outside
   the list are accepted but not validated. Passthrough stays as designed.
3. Network-error test: aresponses turns a raising handler into HTTP 500, not
   a client-side connection error → monkeypatch `SpeechifyClient.speech`
   instead (assertion unchanged).
4. HA 2026 imports the `config_flow` platform unconditionally during entry
   setup (MIGRATION_ERROR/SETUP_ERROR without it) → temporary stub
   `config_flow.py` with `class SpeechifyConfigFlow(ConfigFlow, domain=DOMAIN)`
   lands with this task; Task 5 replaces it.
5. Test-env deps: the `tts` component imports `mutagen` and (via its
   `ffmpeg` dependency) `haffmpeg` → added to the dev extra, pinned to the
   component manifest versions (mutagen 1.48.1, ha-ffmpeg 3.2.2).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_tts.py -v`
Expected: 14 PASS (7 resolver + 7 pipeline).

- [ ] **Step 5: Commit**

```bash
git add custom_components/speechify_tts/tts.py custom_components/speechify_tts/__init__.py tests/test_tts.py
git commit -m "feat: TTS platform with profile resolution and error mapping"
```

---

### Task 5: Config flow + shared voice-selector helper

**Files:**
- Create: `custom_components/speechify_tts/config_flow.py`, `custom_components/speechify_tts/helpers.py`, `custom_components/speechify_tts/strings.json`, `custom_components/speechify_tts/translations/en.json`, `tests/test_config_flow.py`

**Interfaces:**
- Consumes: `SpeechifyClient.list_voices(max_voices=1)` (validation), `Voice` (Task 3); `const.*` (Task 1).
- Produces:
  - `helpers.fetch_voice_select_options(session, token, include_voice_id=None) -> list[dict]` — fetches full catalog, sorts staff picks first (`(staff_pick_rank is None, staff_pick_rank or 0, locale, display_name)`), caps at 500 (always including `include_voice_id` if present in catalog), returns HA selector option dicts `{"value": voice.id, "label": f"{display_name} ({id}) — {locale}, {type}"}`. Raises `SpeechifyApiError` on failure.
  - `SpeechifyConfigFlow(ConfigFlow, domain=const.DOMAIN)` with `VERSION = 1`, steps `user` and `defaults`.
  - `strings.json` `config` section (and identical `translations/en.json`): steps `user` (field `token`) and `defaults` (fields `set_defaults`, `voice`, `model`, `language`), errors `invalid_auth` + `cannot_connect`, abort `already_configured`.

**Flow behavior (exact):**

- Step `user`: single `Text` field `token` (password type in UI via strings). **Duplicate check first** (`sha256` unique id → `_abort_if_unique_id_configured()`), then validate: `list_voices(max_voices=1)`. `SpeechifyApiError` with status 401 → re-show form with `errors={"base": "invalid_auth"}`. Any other `SpeechifyApiError` or `aiohttp.ClientError`/`TimeoutError` → `errors={"base": "cannot_connect"}`, re-show form.
- On valid key: `unique_id = hashlib.sha256(token.encode()).hexdigest()`; `self._abort_if_unique_id_configured()` (abort reason `already_configured`); store token; then fetch voice options via `fetch_voice_select_options`. Fetch OK → show step `defaults`. Fetch failed → **skip step `defaults` entirely**, create the entry with token only, log a warning (Review Focus #4).
- Step `defaults`: fields `set_defaults` (Boolean, default `True`), `voice` (SelectSelector from fetched options), `model` (SelectSelector of `const.MODELS`, default `simba-3.5`), `language` (optional Text). `set_defaults=False` → create entry with token only. Otherwise create entry with `data = {CONF_TOKEN, CONF_DEFAULT_VOICE_ID, CONF_DEFAULT_MODEL, CONF_DEFAULT_LANGUAGE?}` (language only when non-empty).
- `async_create_entry(title="Speechify TTS", data=...)`.

- [ ] **Step 1: Write the failing tests**

`tests/test_config_flow.py`:

```python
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
    return {"voices": [voice_json(f"v{i}") for i in range(count)],
            "has_more": False, "next_cursor": None}


async def _start_flow(hass):
    return await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": config_entries.SOURCE_USER})


async def test_invalid_key_shows_error(aresponses, hass):
    aresponses.add("api.speechify.ai", "/v1/voices", "get",
                   json_response({"error": {"code": "unauthorized", "message": "nope"}}, status=401))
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_config_flow.py -v`
Expected: FAIL — no config flow registered for `speechify_tts` (flow init raises `IntegrationNotLoaded`/`MissingConfigFlow` or returns error).

- [ ] **Step 3: Implement `helpers.py`, `config_flow.py`, `strings.json`, `translations/en.json`**

- `helpers.py` per the Interfaces block (uses `SpeechifyClient`; sort + cap + label exactly as specified).
- `config_flow.py`: `SpeechifyConfigFlow` per the Flow behavior block; build SelectSelector schemas dynamically (`SelectSelector(SelectSelectorConfig(options=[SelectOptionDict(value=..., label=...) ...]))`) from fetched options; `token` field uses `TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))` — HA 2026.x has a real password input type (the pre-2026 "no password flag" note is obsolete).
- `strings.json` + `translations/en.json` (identical content): `config.step.user/data.token`, `config.step.defaults/*`, `config.error.invalid_auth` ("The API key was rejected by Speechify. Check it at platform.speechify.ai."), `config.error.cannot_connect` ("Could not reach the Speechify API."), `config.abort.already_configured` ("This API key is already configured.").

**Adaptations applied (HA 2026.10.4, 2026-12-14):**

1. Flow APIs changed: `async_set_unique_id` is now `async` (must be awaited);
   `async_show_form`/`async_create_entry` are sync (no `await`); schemas use
   `probatio.Schema`/`Required`/`Optional` (voluptuous replacement).
2. Duplicate check runs BEFORE key validation (the plan's own duplicate test
   registers no HTTP mock, and aborting before an API call is strictly better
   UX — an identical key hashes to an identical unique id anyway).
3. `voice` is `Optional` in the defaults schema (the skip path submits only
   `{"set_defaults": False}`); server-side guard re-shows the form with a
   new `voice_required` error string when defaults are requested without a
   voice (one string beyond the plan's list).
4. Multi-request aresponses routes need `repeat=aresponses.INFINITY`
   (validation + catalog fetch = two GETs).
5. Added a sixth test (`test_cannot_connect_on_network_error`) covering the
   non-401 API-error → `cannot_connect` mapping.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_config_flow.py -v`
Expected: 5 PASS. Then full suite: `.venv/bin/pytest -v` → all green.

- [ ] **Step 5: Commit**

```bash
git add custom_components/speechify_tts/ tests/test_config_flow.py
git commit -m "feat: config flow with live key validation and skippable defaults"
```

---

### Task 6: Options flow — defaults editing + voice profile CRUD

**Files:**
- Create: `custom_components/speechify_tts/options_flow.py`, `tests/test_options_flow.py`
- Modify: `custom_components/speechify_tts/config_flow.py` (add `async_get_options_flow` classmethod), `strings.json` + `translations/en.json` (add `options` section)

**Interfaces:**
- Consumes: `fetch_voice_select_options` (Task 5), `const.CONF_PROFILES` and config keys (Task 1), entry data/options shape (spec §10).
- Produces:
  - `SpeechifyOptionsFlow(OptionsFlow)` with steps: `init` (menu), `defaults`, `add_profile`, `edit_profile` (name select → form), `delete_profile` (name select), `delete_confirm`.
  - Registration: `SpeechifyConfigFlow.async_get_options_flow(config_entry)` (`@staticmethod @callback` in HA 2026.x) returning `SpeechifyOptionsFlow()`.
  - Profile dict shape (stored in `entry.options[const.CONF_PROFILES]`, append order = creation order): `{"name", "voice_id", "model", "language"?, "text_normalization", "loudness_normalization"}`.
  - `strings.json`/`translations/en.json` `options` section: menu + all step titles/fields/errors (`duplicate` name error).

**Behavior (exact):**

- `init`: form with one `SelectSelector` (`action`) with values `edit_defaults`, `add_profile`, `edit_profile`, `delete_profile` → dispatch to the matching step.
- `defaults`: same fields as config step `defaults` minus `set_defaults`, prefilled from `entry.data`; on submit update the entry **data** via `self.hass.config_entries.async_update_entry(entry, data={...})`, then return to `init`.
- `add_profile`: form `name` (Text), `voice` (live SelectSelector), `model`, `language` (optional), `text_normalization` (Boolean, default true), `loudness_normalization` (Boolean, default false). Duplicate name → `errors={"name": "duplicate"}`, re-show. On success: append to `entry.options[CONF_PROFILES]` and finish with `self.async_create_entry(data={**entry.options, CONF_PROFILES: profiles})`.
- `edit_profile`: first form selects profile **by name** (immutable name in v1 — the edit form has no name field); second form prefilled; on success replace in place and finish via `async_create_entry`.
- `delete_profile`: select by name → `delete_confirm` step with Boolean `confirm`; False → back to `init`; True → remove and finish via `async_create_entry`.
- Catalog fetch for voice selectors uses `fetch_voice_select_options(session, token, include_voice_id=<current>)`; on failure show `base` error `cannot_connect` (no partial progress).
- **Version check (RESOLVED):** `self.config_entry` works — `OptionsFlow` in HA 2026.10 has no `__init__(config_entry)`; the entry is resolved lazily via the `config_entry` property.

- [ ] **Step 1: Write the failing tests**

`tests/test_options_flow.py`. Drive the flow through the shared flow manager; helper:

```python
"""Tests for the Speechify options flow."""
import aresponses
import pytest
from homeassistant import config_entries

from custom_components.speechify_tts import const
from tests.support import json_response, voice_json, voices_page


async def _start_options(hass, entry):
    return await hass.config_entries.options.async_init(
        entry.entry_id, context={"source": config_entries.SOURCE_USER})


async def _submit(hass, result, user_input):
    # Options flows live under their own manager (hass.config_entries.options);
    # the shared hass.config_entries.flow manager only knows config flows.
    return await hass.config_entries.options.async_configure(
        result["flow_id"], user_input=user_input)
```

(Adaptation, confirmed on first run: options flows are managed by
`hass.config_entries.options` — starting via that manager and continuing via
`hass.config_entries.flow.async_configure` raises `UnknownFlow`.)

Tests (each drives the step sequence end-to-end; mock `/v1/voices` with `voice_json` pages whenever a voice dropdown is built):

- `test_menu_lists_four_actions` — start options flow → `result["type"] == "form"`, schema contains the four action values.
- `test_add_profile_flow` — menu → `add_profile` → submit name/voice/model → `result["type"] == "create_entry"`; `entry.options[const.CONF_PROFILES] == [{"name": "P", "voice_id": "v0", "model": "simba-3.5", "text_normalization": True, "loudness_normalization": False}]` (language key absent when not set).
- `test_add_duplicate_name_rejected` — add "P", then add "P" again → form error `{"name": "duplicate"}`.
- `test_edit_profile_flow` — with one existing profile: menu → `edit_profile` → select "P" → change voice to `v1` → options updated, profile count still 1.
- `test_delete_profile_flow` — menu → `delete_profile` → select "P" → confirm step → submit `confirm=True` → `entry.options.get(CONF_PROFILES, []) == []`.
- `test_edit_defaults_updates_entry_data` — menu → `edit_defaults` → change voice/model → `entry.data[const.CONF_DEFAULT_VOICE_ID]` updated; `entry.options` untouched.

Each test needs the entry registered (`speechify_entry` fixture); it does **not** need to be set up — the options flow only touches `entry.data`/`entry.options`. Seed existing profiles with `hass.config_entries.async_update_entry(entry, options=...)` (a sync `@callback`; `entry.options` itself is a read-only `MappingProxyType`).

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_options_flow.py -v`
Expected: FAIL — starting the options flow errors (no `async_get_options_flow` registered → `OptionsFlowNotSupported`/`ConfigFlowError`).

- [ ] **Step 3: Implement `options_flow.py` + registration + strings**

Per the Behavior block. Build form schemas dynamically (voice options from `fetch_voice_select_options`). Finish every mutating path with `self.async_create_entry(data=...)` where `data` is the **complete** new `entry.options` dict. Add the `options` section to both `strings.json` and `translations/en.json`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_options_flow.py -v` → 6 PASS. Full suite: `.venv/bin/pytest -v` → all green.

- [ ] **Step 5: Commit**

```bash
git add custom_components/speechify_tts/ tests/test_options_flow.py
git commit -m "feat: options flow for defaults and voice profile management"
```

**Adaptations applied (HA 2026.10.4, 2026-12-14):**

1. Options flows live under `hass.config_entries.options` (its own
   `OptionsFlowManager`); continuing them via `hass.config_entries.flow`
   raises `UnknownFlow`. Tests use `options.async_init` + `options.async_configure`.
2. `OptionsFlow` has no `__init__(config_entry)` in 2026.x — the entry is the
   lazy `self.config_entry` property; `async_get_options_flow` is a
   `@staticmethod @callback`; mutating paths finish via the base
   `async_create_entry(data=<complete options dict>)` (no title), which the
   manager writes with `async_update_entry(entry, options=...)`.
3. `entry.options` is a read-only `MappingProxyType`; tests seed profiles via
   `hass.config_entries.async_update_entry` (sync `@callback`, no `await`).
4. Two extra error strings beyond the plan's list: `name_required` (empty
   profile name) and `no_profiles` (edit/delete chosen with zero profiles —
   re-shows the init menu with the error).
5. Profile form split into `_profile_schema()` (name + settings, for add) and
   `_voice_settings_schema()` (settings only, for the immutable-name edit
   form); voice options are fetched once per flow and cached across
   re-shows (duplicate-name error re-shows without re-fetching).
6. Prefill via `add_suggested_values_to_schema` works with probatio markers
   (marker hashes equal the plain string key).

---

### Task 7: `list_voices` discovery service

**Files:**
- Modify: `custom_components/speechify_tts/__init__.py` (register service + handler in `async_setup`), `strings.json` + `translations/en.json` (add `services` section)
- Create: `custom_components/speechify_tts/services.yaml`, `tests/test_services.py`

**Interfaces:**
- Consumes: `SpeechifyClient.list_voices` (Task 3), `const.DOMAIN`/`CONF_TOKEN` (Task 1).
- Produces:
  - Service `speechify_tts.list_voices`; schema (probatio): optional `voice_type` (`probatio.In(["shared", "personal"])`), `locale` (str), `gender` (`probatio.In(["male", "female", "not_specified"])`), `model` (`probatio.In(list(const.MODELS))`). Registered with `supports_response=SupportsResponse.OPTIONAL` so `return_response=True` works.
  - Handler: first entry of `hass.config_entries.async_entries(const.DOMAIN)`; none → `HomeAssistantError("No Speechify TTS entry configured")`. Returns `{"voices": [dataclasses.asdict(v) for v in voices]}` (so `response_variable` works).
  - `services.yaml` with UI selectors for the four fields (name "List voices", description incl. the `response_variable` tip).
  - `strings.json`/`translations/en.json` `services.list_voices` section.

- [ ] **Step 1: Write the failing tests**

`tests/test_services.py`:

```python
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
```

(The service registers in domain `async_setup`, which HA runs when the
component loads — i.e. when the first config entry is set up, or via an
explicit `async_setup_component`. With literally zero entries and no explicit
load the service is absent, which matches production: no entry means no token
and no TTS entity either. The no-entry test therefore sets the component up
explicitly to exercise the handler's "No Speechify TTS entry configured"
guard.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_services.py -v`
Expected: FAIL — service `list_voices` not registered (`ServiceNotFound`).

- [ ] **Step 3: Implement service registration + `services.yaml` + strings**

In `__init__.py`'s `async_setup`: build a `probatio.Schema`, register via `hass.services.async_register(const.DOMAIN, "list_voices", handler, schema=SCHEMA, supports_response=SupportsResponse.OPTIONAL)`; handler per the Interfaces block (client built per call from the entry's token + `async_get_clientsession(hass)`; map `SpeechifyApiError` and `aiohttp.ClientError`/`TimeoutError` to `HomeAssistantError` via the shared `api_error_message`/`NETWORK_ERROR_MESSAGE` helpers). Write `services.yaml` and the `services` strings section.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_services.py -v` → 3 PASS. Full suite green.

- [ ] **Step 5: Commit**

```bash
git add custom_components/speechify_tts/ tests/test_services.py
git commit -m "feat: list_voices discovery service"
```

**Adaptations applied (HA 2026.10.4, 2026-12-14):**

1. Service schemas use `probatio.Schema`/`probatio.In` (HA 2026.x replaced
   voluptuous in core; `hass.services.async_register` accepts it).
2. `return_response=True` requires registering with
   `supports_response=SupportsResponse.OPTIONAL`; otherwise the call raises
   `ServiceValidationError("...can't be called with return_response=True")`.
3. Error copy is shared, not duplicated: extracted `api_error_message()` and
   `NETWORK_ERROR_MESSAGE` into `api.py` and reused them in `tts.py`'s
   `async_speak` so the service and the TTS platform surface identical text.
4. Zero-entry correction (see note under Step 1): the service registers in
   domain `async_setup`, which HA runs when the component loads — not "regardless
   of entries". The no-entry test sets the component up explicitly.
5. Filter test also asserts `gender`/`model` are forwarded (plan only checked
   `type`/`locale`).

---

### Task 8: Live smoke script, README, HACS metadata, license

**Files:**
- Create: `scripts/live_smoke.py`, `README.md`, `hacs.json`, `LICENSE`
- Modify: `.gitignore` (ensure `smoke_test.mp3` ignored — done in Task 1)

**Interfaces:**
- Consumes: `SpeechifyClient` (Task 2) — the script imports it directly (`sys.path` trick or `PYTHONPATH=.`), so it dogfoods the real client.
- Produces: user-facing docs + install metadata.

- [ ] **Step 1: Write `scripts/live_smoke.py`**

Standalone async script (aiohttp):
- Args: `--text` (default `"Hello from Home Assistant"`), `--out` (default `smoke_test.mp3`), `--list-only` (flag).
- Reads `SPEECHIFY_API_KEY` env var; missing → print "Set SPEECHIFY_API_KEY (get one at platform.speechify.ai)" and `sys.exit(2)`.
- Always: list voices → print total count and first 10 (`display_name (id) — locale, type`). This also reveals catalog size (spec open item 15.3).
- Unless `--list-only`: synthesize `--text` with the first voice + `simba-3.5`, write bytes to `--out`, print size and `billable_characters_count` if exposed.
- Non-zero exit + clear message on `SpeechifyApiError`.

- [ ] **Step 2: Verify the no-key path**

Run: `.venv/bin/python scripts/live_smoke.py` (with env var unset)
Expected: exit code 2, the "Set SPEECHIFY_API_KEY" message.

- [ ] **Step 3: Live run with the real key (user supplies `SPEECHIFY_API_KEY`)**

Run: `SPEECHIFY_API_KEY=... .venv/bin/python scripts/live_smoke.py`
Expected: voice list printed; `smoke_test.mp3` written and playable. Record: catalog size (15.3), latency (15.4). Then test language handling (open item 15.1): synthesize one short German phrase with `language="de"` and once with `language="de-DE"`; if bare codes 400, add normalization in `tts.py` (bare → `xx-XX` mapping is NOT invented — instead log a warning and drop the language, letting the voice locale route) and add a unit test.

- [ ] **Step 4: Write `README.md`**

Sections: what it is; install (manual copy to `custom_components/` + HACS custom-repo option); setup walkthrough (API key from platform.speechify.ai, defaults step); voice profiles (Configure menu, using `options.voice_profile` in `tts.speak`); `list_voices` service example with `response_variable`; automation examples (morning announcement with profile; voice picked dynamically from service response); troubleshooting table (401/402/429/too-long/missing-profile); development (`.venv`, `pytest`, live smoke script). English only.

- [ ] **Step 5: Write `hacs.json` + `LICENSE`**

`hacs.json`: `{"name": "Speechify TTS", "render_readme": true, "homeassistant": "2025.1.0"}`
`LICENSE`: MIT, `Copyright (c) 2026 Christian Lehmann`.

- [ ] **Step 6: Commit**

```bash
git add scripts/live_smoke.py README.md hacs.json LICENSE
git commit -m "docs: README, HACS metadata, MIT license, live smoke script"
```

**Adaptations applied (2026-12-14):**

1. Smoke script gains a `--language` flag (plan Step 1 lists only `--text`,
   `--out`, `--list-only`) so Step 3's `de` vs `de-DE` language check can run
   straight from the script instead of editing code.
2. `billable_characters_count` is not carried on `SpeechAudio`, so the script
   prints the byte size only (plan said "if exposed" — it isn't).
3. The script also catches `aiohttp.ClientError`/`TimeoutError` with a clear
   message (plan only named `SpeechifyApiError`).
4. README dev setup uses direct pinned `pip install` of the dev stack rather
   than `pip install -e ".[dev]"` — `pyproject.toml` has no build backend and
   the integration isn't an installable package (tests import it from the repo
   root). Pinned versions mirror the `dev` extra.
5. README `tts.speak` examples verified against HA 2026.10: it's an entity
   service requiring `media_player_entity_id` + `message` (optional
   `options`/`language`/`cache`), and nested templates inside `options` are
   rendered by `template.render_complex`, so the dynamic-`voice_id` example is
   valid.
6. **Step 3 (live run) COMPLETED 2026-12-14** with the user's key (they will
   rotate it after). Results — all spec §15 items confirmed:
   - **Catalog: 1108 voices** (15.3) → the 500-option selector cap is
     load-bearing and works.
   - **Latency: ~0.5–2.1s** for short phrases, 2.13s cold / 0.52–0.56s warm
     (15.4) → far under the 60s timeout.
   - **Language: both `de` and `de-DE` accepted**, each returned a valid
     2.50s/128kbps MP3 (15.1) → passthrough is correct, **no normalization
     code added** (docs were right).
   - Output verified with `file` + mutagen (real MPEG layer III audio), then
     deleted (not committed). `response_variable` end-to-end (15.5) still
     awaits the Task 9 HA acceptance.

---

### Task 9: Acceptance on the user's Home Assistant (manual, user-assisted)

**Files:** none in repo (verification only; fixes, if any, go through TDD in the owning task's style)

- [x] **Step 1: Deploy** *(done 2026-12-14 via a dedicated test container)*

A fresh, isolated HA container `ha-speechify-test` (port 8126, HA **2026.12.0**)
was started with this repo's `custom_components/` bind-mounted read-only and
config in `~/.local/share/ha-speechify-test`. The user's three existing HA
containers (ha-learn-test, ha-kids-learning, ha-mischief-e2e) were left
untouched. Onboarding was pre-seeded via the onboarding/auth APIs (admin user
created); the component was discovered and loaded cleanly.

- [x] **Step 2: Setup via UI** *(done via the config-flow REST API instead of the UI)*

The config entry was created through `POST /api/config/config_entries/flow` —
the same flow the UI runs: the key was **validated live** against the voices
endpoint (no 401), then defaults were stored (`default_voice_id:
henrik-agent` de-DE staff pick #1, `default_model: simba-3.5`, no language
override). Entry `state=loaded`; entity `tts.speechify_tts` present.
**Bug found here and fixed via TDD:** the client returned the audio extension
as `.mp3` (leading dot); the TTS manager compares it against `mp3`, decides
ffmpeg conversion is needed, and fails with `Unknown input format: '.mp3'`
(HTTP 500). Fixed in `api.py` (dot-free extension), tests updated red→green,
committed `4b60e66`, container restarted, re-verified.

- [x] **Step 3: End-to-end speech** *(done via `/api/tts_get_url`; no media player in the test container)*

`tts.speak` needs a media player, which the headless container lacks, so the
identical pipeline (entity → resolver → client → Speechify) was exercised via
the TTS manager's URL endpoint:
- default settings (Henrik, de-DE): valid 5.83s/128kbps MP3;
- per-call `options: {voice_id: harper_32}`: valid 51KB MP3;
- error path (`voice_id: definitely-not-a-real-voice`): mapped message
  `Speechify TTS error (404 voice_not_found): Voice not found...` in the HA
  log (empty 500 body is HA's standard mid-stream behavior).
Audible confirmation for the user: the generated files are kept at
`/tmp/speechify-ha-e2e.mp3` and `/tmp/speechify-ha-narrator.mp3`.

- [x] **Step 4: Profiles + service** *(done via the options-flow API + WebSocket)*

Options flow driven through `POST /api/config/config_entries/options/flow`
(menu → add_profile → create_entry): profile `narrator` (harper_32,
simba-3.5) persisted to `entry.options`. Synthesis with
`options: {voice_profile: narrator}` produced a valid 44KB MP3 (profile
resolution works inside HA). `speechify_tts.list_voices` verified over
WebSocket `call_service` (`success: true`, `locale: de` filter).

- [ ] **Step 5: Assist pipeline (optional)** — user's choice; not applicable
in the headless container (no voice satellite).

- [x] **Step 6: Resolve open items & close out** *(§15 fully resolved)*

15.1–15.4 resolved in Task 8's live run; **15.5 resolved 2026-12-14**: a
throwaway automation called `speechify_tts.list_voices` with
`response_variable: catalog` and rendered `{{ catalog.voices | length }}` →
**44 voices** (HA 2026.12.0). Spec §15 updated; test automation removed.
`v0.1.0` tag: pending the user's final sign-off.

**Adaptations applied (2026-12-14):**

1. Acceptance ran on a **dedicated container** instead of the user's own HA
   (isolation; their instances belong to other projects). The user still does
   the UI walkthrough + audible check, and may repeat it on their real HA.
2. UI-driven steps were replaced by their **REST/WS equivalents** (config
   flow, options flow, `tts_get_url`, WebSocket `call_service`) so the user
   only has to log in and eyeball things.
3. `platform: manual` trigger **no longer exists in HA 2026.12** ("Integration
   'manual' does not provide trigger support") — the response_variable test
   automation used `time_pattern` instead. Worth remembering for any future
   HA-version test harnesses.
4. `.storage` writes are delayed (`SAVE_DELAY = 1` in config_entries) — read
   storage a moment after a flow, or you'll see stale data (this briefly
   looked like an options-flow persistence bug; it wasn't).

---

## Out-of-plan notes for the executor

- **HA version quirks:** PHCC tracks the latest HA release. If any pinned HA internal (`TTSEntity` signature, `OptionsFlow.config_entry`, flow-manager helpers, `async_get_clientsession`) differs, adapt to the installed version and keep the plan's *behavior* identical; note deviations in the commit message.
- **Do not** add runtime dependencies; `manifest.json` stays `requirements: []`.
- **Do not** implement v1 non-goals (spec §3.2) even if trivial (no cloning, no streaming, no SSML, no reauth).
- Keep every user-facing string in `strings.json` AND `translations/en.json`.
