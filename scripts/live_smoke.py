#!/usr/bin/env python3
"""Live smoke test for the Speechify TTS client.

Dogfoods the real client in ``custom_components/speechify_tts/api.py`` — no
Home Assistant required, just the API key. Run from the project root::

    SPEECHIFY_API_KEY=sk_... .venv/bin/python scripts/live_smoke.py

Options:
    --text        text to synthesize (default: "Hello from Home Assistant")
    --out         output audio file   (default: smoke_test.mp3)
    --list-only   only list the voice catalog, do not synthesize
    --language    force a language code (e.g. de or de-DE); default omits it
                  so the voice's own locale is used
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

# Make the project root importable no matter where we are invoked from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import aiohttp  # noqa: E402

from custom_components.speechify_tts import const  # noqa: E402
from custom_components.speechify_tts.api import (  # noqa: E402
    SpeechifyApiError,
    SpeechifyClient,
)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Smoke-test the Speechify TTS API with a real key."
    )
    parser.add_argument(
        "--text",
        default="Hello from Home Assistant",
        help="Text to synthesize (default: %(default)s)",
    )
    parser.add_argument(
        "--out",
        default="smoke_test.mp3",
        help="Output file for the audio (default: %(default)s)",
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="Only list the voice catalog; do not synthesize",
    )
    parser.add_argument(
        "--language",
        default=None,
        help="Force a language code (e.g. de or de-DE); omit to use the "
        "voice's own locale",
    )
    return parser.parse_args()


def _report_error(err: Exception) -> int:
    """Print a clear message for an API/network failure and return exit code 1."""
    if isinstance(err, SpeechifyApiError):
        print(f"Speechify API error ({err.status} {err.code}): {err.message}")
    else:
        print(f"Network error talking to the Speechify API: {err}")
    return 1


async def main() -> int:
    """List voices and (unless --list-only) synthesize --text."""
    args = parse_args()
    token = os.environ.get("SPEECHIFY_API_KEY", "").strip()
    if not token:
        print("Set SPEECHIFY_API_KEY (get one at platform.speechify.ai)")
        return 2

    async with aiohttp.ClientSession() as session:
        client = SpeechifyClient(session, token)

        try:
            voices = await client.list_voices()
        except (SpeechifyApiError, aiohttp.ClientError, TimeoutError) as err:
            return _report_error(err)

        print(f"Catalog: {len(voices)} voices")
        for voice in voices[:10]:
            print(f"  {voice.display_name} ({voice.id}) — {voice.locale}, {voice.type}")

        if args.list_only:
            return 0
        if not voices:
            print("No voices in the catalog — cannot synthesize.")
            return 1

        voice = voices[0]
        started = time.monotonic()
        try:
            audio = await client.speech(
                args.text,
                voice_id=voice.id,
                model=const.DEFAULT_MODEL,
                language=args.language,
            )
        except (SpeechifyApiError, aiohttp.ClientError, TimeoutError) as err:
            return _report_error(err)
        elapsed = time.monotonic() - started

        out_path = Path(args.out)
        out_path.write_bytes(audio.data)
        lang_note = f", language={args.language}" if args.language else ""
        print(
            f"Synthesized {len(args.text)} chars with {voice.display_name} "
            f"({voice.id}){lang_note} in {elapsed:.2f}s"
        )
        print(f"Wrote {len(audio.data)} bytes to {out_path}")
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
