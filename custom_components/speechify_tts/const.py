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

MAX_INPUT_CHARS = 2000

SPEECH_TIMEOUT_SECONDS = 60
VOICES_TIMEOUT_SECONDS = 15
