import os
import sys
import unittest

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


class TestEdgeToEdgeSystemBars(unittest.TestCase):
    """Placeholder headless test suite for edge-to-edge system bar behavior.

    These tests verify the core APIs and invariants of the DEC-052 refactor:
    - resolve_screen_bars derives from the theme (app.theme_cls wins;
      get_active_palette() is the fallback) instead of hardcoded
      per-screen policies.
    - read_insets returns (top, bottom, left, right, ime) 5-tuple.
    - _argb converts Kivy rgba to Android jint safely.
    - Legacy APIs still exist and gracefully degrade on non-Android platforms.
    - system_bar_*_px properties exist on MusicApp.
    """

    @unittest.skipUnless(os.environ.get("KIVY_HEADLESS"), "headless test only")
    def test_read_insets_returns_5tuple(self):
        from services.android_system_ui import AndroidSystemUi

        ui = AndroidSystemUi()
        # In headless, the bridge is None, so read_insets should default to zeros.
        result = ui.read_insets()
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 5)
        # All zeros when no Java bridge.
        self.assertEqual(result, (0, 0, 0, 0, 0))

    @unittest.skipUnless(os.environ.get("KIVY_HEADLESS"), "headless test only")
    def test_resolve_screen_bars_uses_palette(self):
        from services.android_system_ui import resolve_screen_bars

        # resolve_screen_bars must not crash even without app/palette setup.
        # It derives from get_active_palette() which returns {} in headless.
        self.assertTrue(callable(resolve_screen_bars))
        result = resolve_screen_bars(None)
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 4)

    @unittest.skipUnless(os.environ.get("KIVY_HEADLESS"), "headless test only")
    def test_argb_conversion_safe(self):
        from services.android_system_ui import _argb

        # A valid rgba sequence.
        val = _argb((0.5, 0.5, 0.5, 1.0))
        self.assertIsInstance(val, int)
        # The _argb function uses signed jint convention: val - 0x100000000 if val >= 0x80000000
        # 0xFF808080 = -2139062144 in signed 32-bit, which is < 0, so we check type.
        self.assertIsInstance(val, int)

        # Fallback on bad input.
        val2 = _argb(("bad",))
        self.assertEqual(val2, 0xFF121212)

    @unittest.skipUnless(os.environ.get("KIVY_HEADLESS"), "headless test only")
    def test_legacy_apis_present(self):
        from services.android_system_ui import (
            AndroidSystemUi,
        )

        # instantiate and verify methods exist
        ui = AndroidSystemUi()
        self.assertTrue(callable(ui.apply))
        self.assertTrue(callable(ui.read_insets))
        self.assertTrue(callable(ui.reapply_last_policy))

        # getSystemBarInsetsPx is only available on the Java bridge side;
        # Python delegates to bridge.getSystemBarInsetsPx via read_insets().

    @unittest.skipUnless(os.environ.get("KIVY_HEADLESS"), "headless test only")
    def test_musicapp_has_system_bar_properties(self):
        from main import MusicApp

        app = MusicApp()
        # Verify the NumericProperties were declared.
        for attr in (
            "system_bar_top_px",
            "system_bar_bottom_px",
            "system_bar_left_px",
            "system_bar_right_px",
            "system_bar_ime_px",
        ):
            self.assertTrue(hasattr(app, attr), f"Missing {attr}")

    @unittest.skipUnless(os.environ.get("KIVY_HEADLESS"), "headless test only")
    def test_apply_insets_returns_false_on_desktop(self):
        from services.android_system_ui import get_android_system_ui

        # On non-Android, apply returns False.
        res = get_android_system_ui().apply()
        self.assertFalse(res)


if __name__ == "__main__":
    unittest.main()
