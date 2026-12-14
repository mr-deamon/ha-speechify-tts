"""Brand image tests.

Custom integrations may ship brand images in a ``brand/`` folder inside the
integration directory (HA >= 2026.3, brands proxy API). Spec:
https://contributors.home-assistant.io/core/integrations/brands/

- PNG, transparent background
- icon: square, 256x256 (512x512 for @2x)
- logo: brand aspect ratio, shortest side 128-256 (256-512 for @2x)
- dark_* variants for dark backgrounds
"""

import struct
from pathlib import Path

import pytest

BRAND_DIR = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "speechify_tts"
    / "brand"
)

EXPECTED_FILES = [
    "icon.png",
    "icon@2x.png",
    "dark_icon.png",
    "dark_icon@2x.png",
    "logo.png",
    "logo@2x.png",
    "dark_logo.png",
    "dark_logo@2x.png",
]

# Source SVG viewBox: 38 x 24
LOGO_ASPECT = 38 / 24


def png_size(path: Path) -> tuple[int, int]:
    """Return (width, height) from the IHDR chunk, validating the PNG magic."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a valid PNG"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


@pytest.mark.parametrize("name", EXPECTED_FILES)
def test_brand_file_exists(name):
    assert (BRAND_DIR / name).is_file(), f"missing brand/{name}"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("icon.png", (256, 256)),
        ("icon@2x.png", (512, 512)),
        ("dark_icon.png", (256, 256)),
        ("dark_icon@2x.png", (512, 512)),
    ],
)
def test_icon_dimensions(name, expected):
    assert png_size(BRAND_DIR / name) == expected


@pytest.mark.parametrize(
    ("light", "double"),
    [("logo.png", "logo@2x.png"), ("dark_logo.png", "dark_logo@2x.png")],
)
def test_logo_dimensions(light, double):
    w, h = png_size(BRAND_DIR / light)
    # shortest side within 128-256, larger within that range preferred
    assert 128 <= min(w, h) <= 256
    # keeps the source aspect ratio (38:24) within 1%
    assert abs((w / h) - LOGO_ASPECT) / LOGO_ASPECT < 0.01
    # @2x is exactly double and within 256-512 shortest side
    dw, dh = png_size(BRAND_DIR / double)
    assert (dw, dh) == (2 * w, 2 * h)
    assert 256 <= min(dw, dh) <= 512


@pytest.mark.parametrize(
    ("light", "dark"),
    [
        ("icon.png", "dark_icon.png"),
        ("icon@2x.png", "dark_icon@2x.png"),
        ("logo.png", "dark_logo.png"),
        ("logo@2x.png", "dark_logo@2x.png"),
    ],
)
def test_dark_variants_are_distinct(light, dark):
    assert (BRAND_DIR / light).read_bytes() != (BRAND_DIR / dark).read_bytes()
