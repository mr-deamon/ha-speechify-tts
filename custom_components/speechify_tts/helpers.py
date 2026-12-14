"""Shared helpers for the Speechify TTS integration."""
from __future__ import annotations

import aiohttp

from .api import SpeechifyClient, Voice

# Upper bound for voice dropdowns (config flow + options flow selectors).
MAX_SELECT_OPTIONS = 500


def _select_option(voice: Voice) -> dict:
    """Render a catalog voice as an HA SelectSelector option."""
    return {
        "value": voice.id,
        "label": f"{voice.display_name} ({voice.id}) — {voice.locale}, {voice.type}",
    }


async def fetch_voice_select_options(
    session: aiohttp.ClientSession,
    token: str,
    include_voice_id: str | None = None,
) -> list[dict]:
    """Fetch the full voice catalog as HA SelectSelector options.

    Staff picks come first; the list is capped at ``MAX_SELECT_OPTIONS``.
    ``include_voice_id`` is always kept when present in the catalog, even
    if it falls outside the cap (used to preselect a profile's voice).

    Raises:
        SpeechifyApiError: the API rejected the request.
    """
    client = SpeechifyClient(session, token)
    voices = await client.list_voices()
    voices.sort(
        key=lambda v: (
            v.staff_pick_rank is None,
            v.staff_pick_rank or 0,
            v.locale,
            v.display_name,
        )
    )
    options = [_select_option(v) for v in voices]
    if len(options) > MAX_SELECT_OPTIONS:
        options = options[:MAX_SELECT_OPTIONS]
    if include_voice_id and not any(o["value"] == include_voice_id for o in options):
        extra = next((_select_option(v) for v in voices if v.id == include_voice_id), None)
        if extra is not None:
            options.append(extra)
    return options