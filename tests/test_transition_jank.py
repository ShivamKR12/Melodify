"""DEC-031: zero-jank screen transition contracts."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_NO_ARGS", "1")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app_core.navigation_coordinator import NavigationCoordinator
from services.activity_telemetry import get_activity_telemetry


def _src(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class _Ids(dict):
    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc


class TestTransitionInstrumentation(unittest.TestCase):
    def test_headless_switch_reports_phase_breakdown(self):
        sm = SimpleNamespace(
            current="home", width=360, height=640, transition=None,
            has_screen=lambda name: name in ("home", "analytics"),
            get_screen=lambda name: SimpleNamespace(ids={}),
        )
        stub = SimpleNamespace(
            root=SimpleNamespace(ids=_Ids(screen_manager=sm)),
            screen_history=[], active_tab_name="home",
            mini_player_visible=False, mini_player_dismissed=False,
        )
        stub.sync_nav_bar = lambda name: setattr(stub, "active_tab_name", name)
        stub.load_analytics_data = MagicMock()
        stub.ensure_player_carousel = MagicMock()
        stub.load_recently_played_data = MagicMock()
        stub.load_podcasts_data = MagicMock()
        stub.refresh_library_data = MagicMock()
        stub.refresh_cache_size = MagicMock()
        stub.populate_fullscreen_lyrics = MagicMock()

        tel = MagicMock()
        tel.start_trace.return_value = "trace-1"
        with patch("app_core.navigation_coordinator.get_activity_telemetry", return_value=tel):
            NavigationCoordinator(stub).switch_screen("analytics")
        self.assertTrue(tel.child_event.called, "screen_switch_complete must be emitted")
        args, kwargs = tel.child_event.call_args
        self.assertEqual(args[1], "screen_switch_complete")
        attrs = kwargs.get("attrs", {})
        for key in ("build_ms", "transition_ms", "prepare_ms", "cold_build"):
            self.assertIn(key, attrs)
        stub.load_analytics_data.assert_called_once()
        self.assertEqual(sm.current, "analytics")

    def test_device_path_uses_single_tree_and_deferral(self):
        nav = _src(os.path.join("app_core", "navigation_coordinator.py"))
        self.assertIn("from kivy.uix.screenmanager import NoTransition", nav)
        self.assertNotIn("from kivy.uix.screenmanager import FadeTransition", nav)
        self.assertNotIn("from kivy.uix.screenmanager import SlideTransition", nav)
        self.assertIn("transition_in_progress", nav)
        self.assertIn("_prepare_after_transition", nav)
        self.assertIn("_prewarm_lyrics", nav)
        self.assertIn("force=False", nav)
        self.assertIn("lyrics_prewarm", nav)
        bootstrap = _src(os.path.join("app_core", "bootstrap.py"))
        self.assertIn('names=["library", "search", "player", "lyrics"]', bootstrap)

    def test_effects_pause_during_transition(self):
        comp = _src(os.path.join("views", "components.py"))
        self.assertIn("transition_in_progress", comp)
        main = _src("main.py")
        self.assertIn("transition_in_progress = BooleanProperty(False)", main)


if __name__ == "__main__":
    unittest.main(verbosity=2)
