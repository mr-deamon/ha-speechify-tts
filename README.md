# Speechify TTS — Home Assistant integration

A custom Home Assistant integration that adds [Speechify](https://speechify.com)
cloud text-to-speech as a `tts` entity, alongside the built-in engines. It
gives you Speechify's voices (including the staff-pick "Simba" models) through
Home Assistant's standard `tts.speak` service and Assist voice pipelines, with
named **voice profiles** you can reuse from automations.

- **Entity:** `tts.speechify_tts`
- **Domain / services:** `speechify_tts.list_voices`
- **Requires:** a Speechify **Build** API key and a Home Assistant instance
  (tested against HA 2026.10; minimum supported 2025.1).
- **No extra dependencies** — it uses Home Assistant's bundled `aiohttp`.

> This is an unofficial, personal-use integration. It is not affiliated with or
> endorsed by Speechify. Synthesis consumes your Speechify plan/credits.

---

## Installation

### Option A — manual copy

1. Copy the `custom_components/speechify_tts/` folder from this repository into
   your Home Assistant config directory so you end up with
   `<config>/custom_components/speechify_tts/`.
2. Restart Home Assistant.

### Option B — HACS (custom repository)

1. In HACS, open the overflow menu (⋮) → **Custom repositories**.
2. Add this repository's URL and choose category **Integration**.
3. Find **Speechify TTS** in the integration list and install it.
4. Restart Home Assistant.

---

## Setup

1. Get an API key from the Speechify Build platform
   (<https://platform.speechify.ai>).
2. In Home Assistant go to **Settings → Devices & Services → Add Integration**
   and search for **Speechify TTS**.
3. Paste your API key. The key is validated live against the Speechify voices
   endpoint — an invalid key is rejected immediately.
4. The **Default voice settings** step lets you pick a default voice, model and
   language. You can skip it and configure later via **Configure**.

After setup you'll have a `tts.speechify_tts` entity.

---

## Voice profiles

A **profile** bundles a voice, model, language and normalization settings under
a name. Profiles live in the integration's options and can be referenced from
any `tts.speak` call.

To create/edit/delete profiles: **Settings → Devices & Services → Speechify
TTS → Configure**. The menu offers:

- **Edit default voice settings** — the defaults used when a call overrides
  nothing.
- **Add / Edit / Delete voice profile**.

> Profile **names cannot be renamed** in this version. To change a name, delete
> the profile and add it again.

Precedence for every setting is: **call `options` → matching profile → entry
defaults → (language only) the `language` argument**.

### Using a profile in `tts.speak`

```yaml
service: tts.speak
target:
  entity_id: tts.speechify_tts
data:
  media_player_entity_id: media_player.living_room
  message: "Good morning! Here is your update."
  options:
    voice_profile: narrator
```

Per-call `options` keys (all optional): `voice_id`, `model`, `language`,
`voice_profile`, `text_normalization`, `loudness_normalization`.

---

## The `list_voices` service

`speechify_tts.list_voices` returns the voice catalog as JSON so you can browse
or pick voices dynamically. It supports optional filters `voice_type`
(`shared`/`personal`), `locale`, `gender` and `model`, and returns its result
via `response_variable`.

```yaml
service: speechify_tts.list_voices
data:
  locale: de
response_variable: catalog
```

`catalog.voices` is a list of objects with `id`, `display_name`, `type`,
`locale`, `gender`, `models`, `staff_pick_rank`, `tags` and `preview_audio`.

---

## Automation examples

### Morning announcement with a profile

```yaml
automation:
  - alias: "Morning announcement"
    trigger:
      - platform: time
        at: "07:00:00"
    action:
      - service: tts.speak
        target:
          entity_id: tts.speechify_tts
        data:
          media_player_entity_id: media_player.kitchen
          message: "Good morning! It's time to get ready for the day."
          options:
            voice_profile: narrator
```

### Voice picked dynamically from the service response

```yaml
automation:
  - alias: "Lunch with a German voice"
    trigger:
      - platform: time
        at: "12:00:00"
    action:
      - service: speechify_tts.list_voices
        data:
          locale: de
        response_variable: catalog
      - service: tts.speak
        target:
          entity_id: tts.speechify_tts
        data:
          media_player_entity_id: media_player.kitchen
          message: "Das Mittagessen ist fertig."
          options:
            voice_id: "{{ catalog.voices[0].id }}"
```

---

## Troubleshooting

| Symptom | Likely cause / fix |
| --- | --- |
| `401` / "API key was rejected" | The key is wrong or revoked. Create a new one at <https://platform.speechify.ai>, then go to **Settings → Devices & Services → Speechify TTS** and select **Reconfigure** from the entry's three-dot menu. Voice profiles are preserved. |
| `402` / "plan or credits required" | Your Speechify plan is out of credits or the model isn't included. Check your Speechify billing/plan. |
| `429` / rate limit | You're sending too many requests. Slow down or add delays; Speechify applies per-key rate limits. |
| "Message too long for Speechify (2000 character limit)" | Split long text into chunks of ≤ 2000 characters. |
| "Unknown voice profile 'X'" | The profile name doesn't exist. Check the names under **Configure**, or run `speechify_tts.list_voices` to find valid `voice_id`s. |
| "No voice configured" | No default voice is set and the call passed no `voice_id`/`voice_profile`. Set a default under **Configure** or pass one per call. |
| "Could not reach the Speechify API" | Network/DNS issue from your HA host, or the API is briefly down. Verify outbound HTTPS access to `api.speechify.ai`. |
| TTS language list only shows one language (e.g. only English) | Home Assistant filters each engine's languages by the voice-assistant pipeline's language. Change the assistant's language under **Settings → Voice assistants**, and set the integration's language under **Configure** so synthesis matches. |

---

## Known limitations

- The Assist pipeline voice picker does not list Speechify voices (the integration doesn't implement HA's voices API). Pick voices via the `list_voices` service or saved voice profiles.

## Development

This repository includes a pytest suite and a live smoke-test script.

```bash
# one-time setup — create the venv and install the pinned dev/test stack
python -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install \
  pytest pytest-asyncio aresponses \
  pytest-homeassistant-custom-component==0.13.375 \
  mutagen==1.48.1 ha-ffmpeg==3.2.2

# run the test suite (no network access needed)
.venv/bin/pytest

# live smoke test against the real API (uses your key from the environment)
SPEECHIFY_API_KEY=sk_... .venv/bin/python scripts/live_smoke.py
```

(The pinned versions in `pyproject.toml`'s `dev` extra resolve to each other:
Python 3.14 + `pytest-homeassistant-custom-component` 0.13.375 pulls in
Home Assistant 2026.10.4, matching a current production HA. The integration
itself is not pip-installed — tests import `custom_components.speechify_tts`
straight from the repo root.)

The smoke script lists your voice catalog and (unless `--list-only`)
synthesizes `--text` to `--out`, so you can confirm the key, catalog and
synthesis all work outside Home Assistant. See `scripts/live_smoke.py --help`
for `--text`, `--out`, `--list-only` and `--language`.

---

## License

MIT — see [LICENSE](LICENSE).
