# Speechify TTS — Home Assistant Integration

**Date:** 2026-12-14
**Status:** Approved design (approach A), pending implementation plan
**Audience:** Personal use first; repository structure stays release-ready (HACS metadata, tests, MIT license) so publishing later is cheap.

## 1. Purpose & success criteria

A Home Assistant custom integration that speaks through the [Speechify Build API](https://docs.speechify.ai/build/api-reference/overview), modeled on the feature set of [HA-ElevenLabs-Custom-TTS](https://github.com/loryanstrant/HA-ElevenLabs-Custom-TTS): named voice profiles, voice discovery, per-call options.

Success means:

1. Integration installs into a container HA (latest 2026.x), is set up via UI with a Speechify API key, and speaks via `tts.speak` on a media player.
2. Voice profiles can be created/edited/deleted in the UI and selected per call with `options: {voice_profile: "<name>"}`.
3. `speechify_tts.list_voices` returns the (filtered) voice catalog, usable with `response_variable` in automations.
4. Automated test suite (mocked HTTP) passes; a live smoke script works against the real API with a real key.

## 2. Background

### 2.1 Speechify Build API facts (verified 2026-12-14 against docs.speechify.ai)

- Base URL `https://api.speechify.ai`; Bearer token auth (`Authorization: Bearer sk_...`). Keys from platform.speechify.ai. Region pins exist (`eu.`/`us.` subdomains) — out of scope for v1.
- **`POST /v1/audio/speech`** — body: `input` (required; ≤ 2,000 spoken chars, ≤ 20,000 raw incl. SSML), `voice_id` (required), `audio_format` (`wav`|`mp3`|`ogg`|`aac`|`pcm`; default `wav` — always pass explicitly), `model` (`simba-3.0` default; `simba-3.2` English-only; `simba-3.5` recommended, 48 languages), optional `language` (BCP-47, e.g. `en-US`), `options.loudness_normalization` (bool, default false), `options.text_normalization` (bool, default true), plus advanced `output_format`/`pronunciations`/`safety_identifier` (unused in v1). Response 200: JSON with base64 `audio_data`, `audio_format`, `billable_characters_count`, `speech_marks`.
- **`GET /v1/voices`** — paginated (`limit` ≤ 200, opaque `cursor`, `has_more`, `next_cursor`; a short page is NOT the end — keep following `next_cursor` while `has_more`). Filters: `type` (`personal`|`shared`), `locale` (BCP-47 prefix match), `gender`, `model`. Voice fields: `id`, `display_name`, `type`, `locale`, `gender`, `models[]`, `staff_pick_rank`, `tags`, `preview_audio`, `can_manage`, `project_id`.
- **Error envelope** on all non-2xx: `{ "error": { "code", "message", "fields"?, "details"?, "docs_url"? }, "request_id"? }`. `code` is stable/machine-readable; `message` is human-friendly. Notable codes: `unauthorized` (401), `payment_required` (402, plan/credit gates), `rate_limited`/`concurrency_limit_reached` (429, carries `Retry-After`), `model_retired` (400; `simba-english`/`simba-multilingual` retired from API version 2026-09-21), `voice_not_found`.
- No speed/pitch parameter — those would require SSML `<prosody>` (not in v1; see §3.2).
- Docs expose an MCP server (`https://docs.speechify.ai/_mcp/server`, tool `searchDocs`) and `llms.txt` index — useful references during implementation.

### 2.2 Reference integration

HA-ElevenLabs-Custom-TTS: HACS custom component; config flow (API key), native TTS platform, voice profiles managed via UI, `get_voices` discovery service, per-call `options:` on `tts.speak`. Its changelog documents pitfalls we deliberately avoid: deprecated timeout API swallowing failures, API key stored as unique ID, missing translations file, raw HTTP responses dumped into logs.

## 3. Scope

### 3.1 In v1

- Custom component `speechify_tts` (domain), single config entry per workspace (duplicate keys blocked).
- Config flow: API key (live-validated) + defaults (voice, model, language).
- Voice profiles: named presets (voice_id, model, language, text/loudness normalization) managed via options flow menu.
- TTS platform entity with settings precedence: entry defaults < profile < per-call options.
- `speechify_tts.list_voices` discovery service with filters.
- Tests (mocked HTTP) + live smoke script + HACS metadata + README (English).

### 3.2 Explicit non-goals (v1)

- Voice cloning management (API create/delete of clones).
- Streaming endpoint (`POST /v1/audio/stream`) and long-form text chunking.
- SSML speed/pitch/volume control (no Speechify speed param exists; `<prosody>` wrapper is a later add).
- Pronunciation/IPA dictionaries, `safety_identifier`, custom `output_format`.
- Automatic reauth flow when a key is revoked (error + clear log only).
- Non-English UI translations.
- CI workflows (tests + `hacs.json` keep it release-ready without the overhead).
- Region-pinned endpoints (`eu.`/`us.`).
- HA voices API (`async_get_supported_voices`): the Assist pipeline voice picker stays empty; pick voices via the `list_voices` service or saved profiles.

## 4. Architecture

### 4.1 Repository layout

```
speechifyai-tts/
├── custom_components/speechify_tts/
│   ├── __init__.py        # entry setup/unload; registers list_voices service
│   ├── api.py             # SpeechifyClient + SpeechifyApiError + Voice dataclass
│   ├── config_flow.py     # API key validation + defaults
│   ├── options_flow.py    # menu: edit defaults / add / edit / delete profiles
│   ├── tts.py             # SpeechifyTTSEntity (TTSEntity subclass)
│   ├── const.py           # domain, endpoints, model ids, defaults, config keys
│   ├── manifest.json      # requirements: [] (aiohttp ships with HA core)
│   ├── services.yaml      # service docs for Developer Tools UI
│   ├── strings.json
│   └── translations/en.json
├── tests/
│   ├── conftest.py
│   ├── test_api.py
│   ├── test_config_flow.py
│   ├── test_options_flow.py
│   ├── test_tts.py
│   └── test_services.py
├── scripts/live_smoke.py  # real-API smoke test (SPEECHIFY_API_KEY env var)
├── docs/superpowers/specs/ # design docs (this file)
├── hacs.json
├── README.md
├── LICENSE                # MIT
└── pyproject.toml         # pytest config + dev dependencies
```

### 4.2 Component boundaries

- **`api.py`** is the only module that knows HTTP. It takes an `aiohttp.ClientSession` + token, exposes typed methods, raises typed exceptions. No HA imports except typing.
- **`tts.py`** resolves settings (defaults → profile → call options) and calls `api.speech()`; maps exceptions to `HomeAssistantError`.
- **`config_flow.py` / `options_flow.py`** own the config-entry data shape; both build on `api.py` for live validation and voice dropdowns.
- **`__init__.py`** wires entry setup/teardown and the domain service.
- Dependencies flow one way: flows/tts → api; api → nothing project-internal.

## 5. API client (`api.py`)

- `SpeechifyClient(session: aiohttp.ClientSession, token: str, base_url: str = "https://api.speechify.ai")`.
- `async speech(text, voice_id, model, audio_format="mp3", language=None, text_normalization=True, loudness_normalization=False) -> SpeechAudio(extension, data: bytes)`
  - POSTs `/v1/audio/speech`; always sends `audio_format="mp3"` unless told otherwise; base64-decodes `audio_data`; returns `(".mp3", bytes)`.
- `async list_voices(voice_type=None, locale=None, gender=None, model=None, max_voices=None) -> list[Voice]`
  - GETs `/v1/voices` with filters; follows pagination (`limit=200`, follow `next_cursor` while `has_more`) and returns the full list — or stops early once `max_voices` voices are collected (used for cheap auth validation, e.g. `max_voices=1`).
- `Voice` dataclass: `id, display_name, type, locale, gender, models, staff_pick_rank, tags, preview_audio` (unknown/extra fields ignored).
- `SpeechifyApiError(code: str, message: str, status: int, request_id: str | None)` raised on any non-2xx, built from the error envelope; `fields` (validation errors) appended to the message when present.
- Explicit `aiohttp.ClientTimeout(total=60)` on synthesis requests (speech generation can be slow); shorter (15s) for voice listing. Never use deprecated per-request timeout kwargs.
- Uses the session from HA's `async_get_clientsession(hass)`; no new dependencies.

## 6. Config flow

- **Step 1 — API key:** `Text` input, password-type. Validated live: `list_voices(max_voices=1)` (single page fetch). 401/invalid → form error `invalid_auth` (strings.json message). Success → entry created.
- **Unique ID:** SHA-256 hash of the API key, so the same key cannot be set up twice (avoids the reference's "API key as unique ID" mistake — the raw key is never the unique ID).
- **Step 2 — Defaults:** single form with:
  - `voice` — `SelectSelector` whose options are built live from the account catalog (label `Display name (id) — locale, type`; value = voice id).
  - `model` — `SelectSelector` [`simba-3.5` (default), `simba-3.2`, `simba-3.0`].
  - `language` — optional text (e.g. `de-DE`).
  - The step is **skippable**. If no default voice is configured, a `tts.speak` call without a profile or explicit `voice_id` option fails with a clear "configure a default voice or voice profile first" error — no silent fallback voice.
  - `model` — `SelectSelector` [`simba-3.5` (default), `simba-3.2`, `simba-3.0`].
  - `language` — optional text (e.g. `de-DE`).
- Entry title: "Speechify TTS" (plus account hint if available).

## 7. Voice profiles & options flow

- Options flow opens a **menu**:
  1. **Edit defaults** — same form as config step 2, prefilled; updates entry data via `async_update_entry`.
  2. **Add voice profile** — form: `name` (text), `voice` (live SelectSelector, current voice preselected), `model`, `language`, `text_normalization` (bool, default true), `loudness_normalization` (bool, default false).
  3. **Edit voice profile** — select profile by name → same form prefilled. Matched by name; duplicate names rejected with a form error.
  4. **Delete voice profile** — select profile by name → confirmation step.
- Profiles stored in `entry.options["profiles"]` (list of dicts, ordered by creation). Survive restarts; no storage file needed.
- Live voice dropdowns: catalog fetched with pagination; capped at 500 voices for dropdown building (sorted: staff picks first, then by locale/name); the currently-selected voice is always included even beyond the cap.

## 8. TTS platform (`tts.py`)

- `SpeechifyTTSEntity(TTSEntity)`; entity id `tts.speechify_tts` (default naming); supports `tts.speak`, `tts.cloud_say`, Assist pipelines.
- `async_get_tts_audio(message, language, options)` → `(extension, data)` or raise:
  1. **Length guard:** if `len(message)` > 2,000 characters → `HomeAssistantError` ("message too long for Speechify (2,000 character limit)") before any API call. (v1 wraps nothing in SSML, so raw length equals spoken length; users sending their own SSML may be rejected slightly early — acceptable.)
  2. **Settings resolution** (later wins): entry defaults (voice, model, language) → profile named in `options["voice_profile"]` (missing profile → clear error naming available profiles) → explicit keys in `options` (`voice_id`, `model`, `language`, `text_normalization`, `loudness_normalization`).
  3. **Call** `api.speech(...)`; return `(".mp3", bytes)`.
  4. **Language handling:** if no language resolved from profile/options, pass HA's `language` argument through as-is; verify live whether bare ISO-639-1 codes (`de`) are accepted or `de-DE` form is required (open item §15.1) and normalize if needed.
- `SpeechifyApiError` → `HomeAssistantError` with message: `Speechify TTS error (<status> <code>): <message>` — status + code + API message only, never headers/body dumps; `request_id` logged at debug level.
- No auto-retry on 429/5xx in v1 (calls are user-triggered; error message mentions rate limiting / retry guidance when applicable).

## 9. Services

- **`speechify_tts.list_voices`** — registered once at domain level (`__init__.py`); at call time uses the first loaded config entry (none → `HomeAssistantError` "no Speechify TTS entry configured").
  - Fields (all optional): `voice_type` (select `shared`|`personal`), `locale` (string), `gender` (select `male`|`female`|`not_specified`), `model` (select of the three model ids).
  - Response: `{"voices": [{id, display_name, type, locale, gender, models, staff_pick_rank, tags, preview_audio}]}` — automation-friendly via `response_variable`.
- `services.yaml` documents the service for the Developer Tools UI.

## 10. Configuration data model

- `entry.data` (set at config flow; "Edit defaults" in options flow updates it in place):
  - `token` (str, required)
  - `default_voice_id` (str | absent)
  - `default_model` (str, default `simba-3.5`)
  - `default_language` (str | absent)
- `entry.options`:
  - `profiles` (list of `{name, voice_id, model, language?, text_normalization, loudness_normalization}`)
- Config keys centralized in `const.py` (`CONF_TOKEN`, `CONF_DEFAULT_VOICE_ID`, …).

## 11. Error handling summary

| Situation | Behavior |
| --- | --- |
| Invalid key at setup | Config form error `invalid_auth`, no entry created |
| Key revoked later (401) | `HomeAssistantError` with clear "check your API key" wording; entity stays loaded; reauth flow is v1.x |
| Plan/credit gate (402) | Error mentions plan/credits requirement + `error.code` |
| Rate limited (429) | Error mentions rate limit; `Retry-After` surfaced if present; no auto-retry |
| Voice not found (404/`voice_not_found`) | Error names the voice id |
| Retired model (`model_retired`) | Error explains model retired; suggests `simba-3.5` |
| Message > 2,000 chars | Rejected client-side with readable error |
| Missing profile name | Error lists available profile names |
| Network/timeout | Clear message; next attempt unaffected |
| All errors | Log line includes status, `error.code`, `request_id` (debug); user-facing message stays short |

## 12. Testing & verification

- **Stack:** `pytest` + `pytest-homeassistant-custom-component` (version matched to target HA release) + `aresponses` for HTTP mocking.
- **Suites:**
  - `test_api.py`: request headers/body shape, base64 decode, pagination loop (incl. short-page-but-`has_more` case), `max_voices` early stop, error envelope → `SpeechifyApiError` mapping (401/402/429/400 validation).
  - `test_config_flow.py`: invalid key blocked, successful setup stores hashed unique id, defaults stored, duplicate-key rejection.
  - `test_options_flow.py`: menu navigation, defaults edit, profile add/edit/delete, duplicate profile name rejected, voice beyond cap still selectable.
  - `test_tts.py`: precedence defaults < profile < call options, missing profile error, length guard, happy path returns mp3 bytes, error mapping to `HomeAssistantError`.
  - `test_services.py`: filters passed through, pagination aggregated, no-entry error.
- **Live smoke:** `scripts/live_smoke.py` — reads `SPEECHIFY_API_KEY` env var, lists voices (prints count + first 10), synthesizes "Hello from Home Assistant" to `smoke_test.mp3`. Run manually during development; never in CI.
- **Acceptance:** copy `custom_components/speechify_tts/` into the container HA config, restart, set up via UI, `tts.speak` to a media player, create a profile, use it in an automation.

## 13. Compatibility & metadata

- `manifest.json`: domain `speechify_tts`, name "Speechify TTS", `config_flow: true`, `iot_class: "cloud_polling"`, version `0.1.0`, `requirements: []` (aiohttp is an HA core dependency).
- `hacs.json`: `homeassistant: "2025.1.0"` floor (modern `TTSEntity`, options-flow menus, `response_variable` all exist by then), `render_readme: true`.
- `strings.json` + `translations/en.json` (English only; both files — the reference's missing-translations bug is the cautionary tale).
- License MIT. README: install (manual + HACS custom repo), setup, profiles, service examples, automation examples.

## 14. Decisions log

| Decision | Choice | Rejected alternative & why |
| --- | --- | --- |
| Base approach | Greenfield custom component (A) | Fork of HA-ElevenLabs-Custom-TTS (B): inherits legacy quirks + more surface than a 2-endpoint API needs. Official `speechify` Python SDK (C): extra dependency for two REST calls; revisit if cloning/streaming land. |
| HTTP layer | Hand-rolled thin `aiohttp` client | Official SDK (adds pip dep, release-cadence risk). |
| Profile management | Proper HA options flow (menu) | Reference's config-flow wizard (clunkier). |
| Voice picking in forms | Live `SelectSelector` from catalog, capped at 500 | Free-text voice id (error-prone); unbounded dropdown (catalog can be large). |
| Audio format | Fixed mp3 requested | wav (bigger, default may change per docs). |
| Long text | Hard error > 2,000 chars | Auto-chunking (breaks sentence prosody; complexity). |
| Discovery service name | `list_voices` | `get_voices` (ElevenLabs parity) — renameable at implementation if preferred. |
| 401 after setup | Error + log | Reauth flow (deferred to v1.x). |
| Assist voice picker | Skip in v1 — no `async_get_supported_voices` (user decision 2026-12-14); `list_voices` service + profiles cover voice choice | Implement voices API (extra scope beyond spec; pipeline picker would need live catalog calls per language). |

## 15. Open items to verify during implementation (live key available)

1. **Language codes:** ~~does `POST /v1/audio/speech` accept bare ISO-639-1 (`de`) or require region form (`de-DE`)?~~ **RESOLVED 2026-12-14 (live run):** both bare `de` and regional `de-DE` are accepted and return valid audio (2.50s, 128kbps). Passthrough design is correct — **no normalization needed.**
2. **API versioning:** ~~check `get-started/introduction` whether a version header/param is required.~~ **RESOLVED 2026-12-14 (docs + live run):** raw HTTP callers need only `Authorization: Bearer <key>`; no version header is sent or required. Confirmed live (all calls succeeded without one).
3. **Catalog size:** ~~actual number of voices for the user's workspace.~~ **RESOLVED 2026-12-14 (live run):** **1108 voices.** This exceeds the 500-option selector cap, so `MAX_SELECT_OPTIONS=500` (staff picks first) is load-bearing and works as designed.
4. **Synthesis latency:** ~~on `simba-3.5`.~~ **RESOLVED 2026-12-14 (live run):** ~0.5–2.1s for short phrases (2.13s first/cold call, 0.52–0.56s after). Far under the 60s timeout.
5. **`response_variable`** behavior on `speechify_tts.list_voices` in the user's HA version: **RESOLVED 2026-12-14 (live container, HA 2026.12.0):** a throwaway automation called the service with `locale: de`, captured the result via `response_variable: catalog`, and rendered `{{ catalog.voices | length }}` → **44 voices**. Service also verified over WebSocket `call_service` (`success: true`). Registered `SupportsResponse.OPTIONAL` as designed.

## 16. Risks

- **API churn:** Speechify is evolving fast (models already retired twice: `simba-english`/`simba-multilingual` from 2026-09-21). Mitigation: model ids in one `const.py` list; `model_retired` handled with a helpful message.
- **Docs drift:** endpoint details verified against docs on 2026-12-14; the live smoke script doubles as a drift detector.
- **Billing:** every `tts.speak` consumes credits (`billable_characters_count`); length guard + explicit failures keep accidental spend low.