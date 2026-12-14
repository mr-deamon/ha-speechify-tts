"""Config flow for Speechify TTS.

TEMPORARY STUB (Task 4): HA 2026.x imports the ``config_flow`` platform
unconditionally when setting up a config entry (config_entries.py), so entry
setup fails without this module. Task 5 replaces this with the real flow.
"""
from homeassistant.config_entries import ConfigFlow

from .const import DOMAIN


class SpeechifyConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Speechify TTS config flow (implemented in Task 5)."""