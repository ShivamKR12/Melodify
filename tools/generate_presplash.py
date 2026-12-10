"""Render the Android presplash logo from the Material Design Icons font.

The old 512x512 asset was drawn with ImageDraw primitives (ellipse + hand-placed
note), so its edges aliased when p4a scaled it on high-density screens. This
script rasterises the same `music-note` glyph used by `views/screens/splash.kv`
(U+F0387 in KivyMD's materialdesignicons-webfont.ttf) from real font outlines at
4x supersampling, then downsamples with LANCZOS for clean edges at any size.

Usage::

    python tools/generate_presplash.py [--size 1024] [--font PATH] [--output PATH]

Requires Pillow and the project's KivyMD dependency (for the icon font path).
"""
from __future__ import annotations

import argparse
import os
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

# Material 3 Light palette used by the app / android.presplash_color (#FAFAFC).
BACKGROUND = (250, 250, 252)
CIRCLE = (234, 234, 254)
GLYPH = (94, 92, 230)

# KivyMD name -> codepoint (kivymd/icon_definitions.py) and splash.kv icon.
ICON_NAME = "music-note"
ICON_CODEPOINT = "\U000f0387"

# Proportions of the legacy 512x512 asset, preserved for visual continuity.
CIRCLE_RADIUS_RATIO = 120.0 / 512.0
GLYPH_HEIGHT_RATIO = 137.0 / 512.0
SUPERSAMPLE = 4


def icon_font_path(explicit: Optional[str] = None) -> str:
    """Resolve the Material Design Icons webfont shipped with KivyMD."""
    if explicit:
        if not os.path.isfile(explicit):
            raise FileNotFoundError(f"icon font not found: {explicit}")
        return explicit
    try:
        import kivymd

        candidate = os.path.join(
            os.path.dirname(os.path.abspath(kivymd.__file__)),
            "fonts",
            "materialdesignicons-webfont.ttf",
        )
        if os.path.isfile(candidate):
            return candidate
    except ImportError:
        pass
    repo_candidate = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "assets", "fonts", "materialdesignicons-webfont.ttf",
    )
    if os.path.isfile(repo_candidate):
        return repo_candidate
    raise FileNotFoundError(
        "Material Design Icons font not found; pass --font PATH or install KivyMD"
    )


def _centered_text_bbox(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont,
                        canvas: int) -> tuple[int, int]:
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    return (canvas - (right - left)) // 2 - left, (canvas - (bottom - top)) // 2 - top


def generate_presplash(size: int = 1024, font_path: Optional[str] = None,
                       supersample: int = SUPERSAMPLE) -> Image.Image:
    """Return a crisp RGB presplash image of the requested pixel ``size``."""
    if size < 256:
        raise ValueError("size must be >= 256")
    canvas = size * max(1, int(supersample))
    path = icon_font_path(font_path)

    image = Image.new("RGB", (canvas, canvas), BACKGROUND)
    draw = ImageDraw.Draw(image)

    radius = round(canvas * CIRCLE_RADIUS_RATIO)
    mid = canvas // 2
    draw.ellipse((mid - radius, mid - radius, mid + radius, mid + radius), fill=CIRCLE)

    # Calibrate font size so the glyph's ink height matches the legacy ratio,
    # independent of the font's ascent/descent metrics.
    probe = ImageFont.truetype(path, 1000)
    _, top, _, bottom = probe.getbbox(ICON_CODEPOINT)
    probe_height = max(1, bottom - top)
    target_height = canvas * GLYPH_HEIGHT_RATIO
    font = ImageFont.truetype(path, max(1, round(1000 * target_height / probe_height)))
    x, y = _centered_text_bbox(draw, ICON_CODEPOINT, font, canvas)
    draw.text((x, y), ICON_CODEPOINT, font=font, fill=GLYPH)

    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=1024)
    parser.add_argument("--supersample", type=int, default=SUPERSAMPLE)
    parser.add_argument("--font", default=None, help="path to materialdesignicons-webfont.ttf")
    parser.add_argument("--output", default=None, help="output PNG path")
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    output = args.output or os.path.join(root, "assets", "presplash.png")
    image = generate_presplash(args.size, args.font, args.supersample)
    image.save(output, "PNG", optimize=True)
    print(f"wrote {output} ({image.size[0]}x{image.size[1]}, {os.path.getsize(output)} bytes, "
          f"icon={ICON_NAME})")


if __name__ == "__main__":
    main()
