"""OI-030: Android presplash must be a crisp icon-font render, not primitive art."""
import os
import sys
import unittest
from collections import Counter

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_NO_ARGS", "1")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PIL import Image

BACKGROUND = (250, 250, 252)  # == android.presplash_color #FAFAFC
CIRCLE = (234, 234, 254)
GLYPH = (94, 92, 230)
BASE_COLORS = {BACKGROUND, CIRCLE, GLYPH}


def _src(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class TestPresplashAsset(unittest.TestCase):
    def test_asset_is_high_resolution_and_matches_theme(self):
        path = os.path.join(ROOT, "assets", "presplash.png")
        self.assertTrue(os.path.isfile(path), "assets/presplash.png missing")
        with Image.open(path) as im:
            self.assertIn(im.mode, ("RGB", "RGBA"))
            self.assertGreaterEqual(im.size[0], 1024)
            self.assertGreaterEqual(im.size[1], 1024)
            rgb = im.convert("RGB")
            self.assertEqual(rgb.getpixel((0, 0)), BACKGROUND)
            self.assertEqual(rgb.getpixel((rgb.width - 1, 0)), BACKGROUND)
            # Circle interior and full-glyph pixels at the preserved positions.
            self.assertEqual(rgb.getpixel((512, 300)), CIRCLE)
            counts = Counter(rgb.getdata())
            self.assertGreater(counts[GLYPH], 5000, "music-note glyph not rendered")
            blended = sum(n for col, n in counts.items() if col not in BASE_COLORS)
            self.assertGreater(blended, 1000, "edges are not antialiased")

    def test_generator_uses_icon_font_and_supersampling(self):
        from tools.generate_presplash import ICON_CODEPOINT, icon_font_path

        self.assertEqual(ICON_CODEPOINT, "\U000f0387")  # MDI "music-note"
        font = icon_font_path()
        self.assertTrue(os.path.isfile(font), f"icon font missing: {font}")
        source = _src(os.path.join("tools", "generate_presplash.py"))
        self.assertIn("materialdesignicons-webfont.ttf", source)
        self.assertIn("LANCZOS", source)
        self.assertIn("SUPERSAMPLE", source)

    def test_buildozer_presplash_unchanged(self):
        spec = _src("buildozer.spec")
        self.assertIn("presplash.filename = %(source.dir)s/assets/presplash.png", spec)
        self.assertIn("android.presplash_color = #FAFAFC", spec)


if __name__ == "__main__":
    unittest.main(verbosity=2)
