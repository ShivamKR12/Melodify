"""Regression: clean artwork-to-dark Now Playing gradient by default.

ce32c96 flipped the property default to False but left persisted/default DB
settings at True, and the shader mixed three vibrant swatches. Lock all three
fixes so the muddy multicolour overlay cannot return silently.
"""
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def src(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class TestCleanPlayerGradient(unittest.TestCase):
    def test_property_default_off(self):
        self.assertIn("animated_bg_enabled = BooleanProperty(False)", src("main.py"))

    def test_db_seed_default_off(self):
        self.assertIn('("animated_bg_enabled", "False")', src(os.path.join("models", "database.py")))

    def test_state_migrates_existing_installs(self):
        state = src(os.path.join("app_core", "state.py"))
        self.assertIn('get_setting("animated_bg_enabled", "False")', state)
        self.assertIn("animated_bg_clean_gradient_v2", state)
        self.assertIn('set_setting("animated_bg_enabled", "False")', state)

    def test_shader_uses_single_dominant_hue(self):
        comp = src(os.path.join("views", "components.py"))
        self.assertIn("base_rgb = (", comp)
        self.assertNotIn('s_rgb = sw.get("vibrant")', comp)
        self.assertNotIn('t_rgb = sw.get("light_vibrant")', comp)

    def test_kv_overlay_disabled_when_off(self):
        for rel in (os.path.join("views", "screens", "player.kv"),
                    os.path.join("views", "screens", "lyrics.kv")):
            self.assertIn("disabled: not app.animated_bg_enabled", src(rel))


if __name__ == "__main__":
    unittest.main(verbosity=2)
