"""Test fixtures for the Speechify TTS integration."""
import pytest
import pytest_socket
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.speechify_tts.const import (
    CONF_DEFAULT_MODEL,
    CONF_DEFAULT_VOICE_ID,
    CONF_TOKEN,
    DOMAIN,
)

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def socket_enabled():
    """Re-enable sockets so aresponses can run its local mock server.

    PHCC blocks ALL socket creation per test (pytest-homeassistant-custom-component#154),
    which breaks aresponses' local HTTP server. Overriding pytest-socket's own
    ``socket_enabled`` fixture as autouse makes pytest-socket's setup hook restore
    real sockets for every test (it checks for this fixture name and enables them).
    We then re-apply a connect guard limited to localhost, so real outbound network
    calls (e.g. to api.speechify.ai) still fail fast instead of hitting the API.
    """
    pytest_socket.enable_socket()
    pytest_socket.socket_allow_hosts(["127.0.0.1", "::1"], allow_unix_socket=True)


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
