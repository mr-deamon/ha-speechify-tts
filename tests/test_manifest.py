"""Manifest tests.

HACS validation requires these keys in ``manifest.json``:
https://www.hacs.xyz/docs/publish/integration/#manifestjson
"""

import json
from pathlib import Path

MANIFEST = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "speechify_tts"
    / "manifest.json"
)

# Keys HACS refuses an integration repository without.
HACS_REQUIRED_KEYS = (
    "domain",
    "name",
    "version",
    "documentation",
    "issue_tracker",
    "codeowners",
)


def test_manifest_has_hacs_required_keys():
    manifest = json.loads(MANIFEST.read_text())
    missing = [key for key in HACS_REQUIRED_KEYS if key not in manifest]
    assert not missing, f"manifest.json missing HACS-required keys: {missing}"
    # HACS contacts maintainers through codeowners; an empty list is useless.
    assert manifest["codeowners"], "codeowners must not be empty"