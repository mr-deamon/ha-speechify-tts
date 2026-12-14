"""Constants for the Speechify TTS integration."""

DOMAIN = "speechify_tts"

API_BASE_URL = "https://api.speechify.ai"
SPEECH_ENDPOINT = "/v1/audio/speech"
VOICES_ENDPOINT = "/v1/voices"

CONF_TOKEN = "token"
CONF_DEFAULT_VOICE_ID = "default_voice_id"
CONF_DEFAULT_MODEL = "default_model"
CONF_DEFAULT_LANGUAGE = "default_language"
CONF_PROFILES = "profiles"

DEFAULT_MODEL = "simba-3.5"
MODELS = ("simba-3.5", "simba-3.2", "simba-3.0")

# Languages documented for the simba-3.5 model (docs.speechify.ai
# /docs/language-support, fetched 2026-12-14): 48 ISO 639-1 codes, each
# accepted with or without an ISO 3166-1 region ("pt", "pt-BR", "pt-PT" all
# valid; codes outside the list are accepted but not validated by the API).
# The regional locales are the staff-pick locales from the same page — the
# locales GET /v1/voices reports — so configured/profile languages and HA
# language arguments pass HA's strict language validation for TTS entities.
SUPPORTED_LANGUAGES = (
    # simba-3.5 language codes
    "ar", "be", "bn", "bs", "ca", "cs", "da", "de", "el", "en",
    "es", "fa", "fi", "fr", "gu", "he", "hi", "hr", "hu", "id",
    "it", "ja", "ka", "kk", "ko", "la", "ms", "mr", "my", "nl",
    "no", "pl", "pt", "ro", "ru", "sk", "sl", "sr", "sv", "ta",
    "te", "th", "tl", "tr", "uk", "ur", "vi", "zh",
    # staff-pick locales (voice locales as reported by GET /v1/voices)
    "ar-AE", "bn-IN", "ca-ES", "cs-CZ", "da-DK", "de-DE", "el-GR", "en-GB",
    "en-US", "es-ES", "es-MX", "fa-IR", "fi-FI", "fr-FR", "gu-IN", "he-IL",
    "hi-IN", "hr-HR", "hu-HU", "id-ID", "it-IT", "ja-JP", "ka-GE", "kk-KZ",
    "ko-KR", "mr-IN", "ms-MY", "nb-NO", "nl-NL", "pl-PL", "pt-BR", "pt-PT",
    "ro-RO", "ru-RU", "sk-SK", "sl-SI", "sv-SE", "ta-IN", "te-IN", "th-TH",
    "tr-TR", "uk-UA", "ur-IN", "vi-VN", "zh-CN", "fil-PH",
)

MAX_INPUT_CHARS = 2000

SPEECH_TIMEOUT_SECONDS = 60
VOICES_TIMEOUT_SECONDS = 15
