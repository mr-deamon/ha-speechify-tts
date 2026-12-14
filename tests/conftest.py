"""Test fixtures for the Speechify TTS integration."""
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.speechify_tts.const import (
    CONF_DEFAULT_MODEL,
    CONF_DEFAULT_VOICE_ID,
    CONF_TOKEN,
    DOMAIN,
)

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
