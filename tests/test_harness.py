"""Smoke test: the HA test harness itself works."""
from custom_components.speechify_tts import const


async def test_harness_runs(hass, enable_custom_integrations):
    assert hass is not None


def test_constants():
    assert const.DOMAIN == "speechify_tts"
    assert const.DEFAULT_MODEL == "simba-3.5"
    assert const.MODELS == ("simba-3.5", "simba-3.2", "simba-3.0")
    assert const.MAX_INPUT_CHARS == 2000
