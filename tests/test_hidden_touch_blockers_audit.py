"""Audit EVERY screen for hidden widgets that still swallow touches.

Kivy's ``Widget.on_touch_down`` returns True for a disabled widget that
collides, so an overlay with ``opacity: 0`` / ``disabled: True`` but a real
size silently blocks every tap underneath it (2026-12-02 Home regression,
2026-12-04 search-clear regression). ``test_loading_effects.py`` checks only
the screens it happens to instantiate; this suite forces every lazy screen to
build and walks the whole app tree.
"""
import os
import sys
import unittest

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from kivy.clock import Clock
from kivy.uix.screenmanager import NoTransition
from kivymd.app import MDApp

from main import MusicApp

SCREEN_NAMES = [
    "splash", "home", "search", "library", "settings", "player",
    "analytics", "wrapped", "notifications", "recently_played", "album",
    "artist", "playlist", "browse", "podcasts", "mood", "equalizer",
    "listen_together", "auth", "favorites", "lyrics",
]


def _reachable(widget):
    node = getattr(widget, "parent", None)
    while node is not None and node is not node.parent:
        if getattr(node, "disabled", False):
            return False
        if node.width <= 0 or node.height <= 0:
            return False
        node = getattr(node, "parent", None)
    return True


def find_blockers(root):
    return [
        w for w in root.walk()
        if getattr(w, "disabled", False)
        and getattr(w, "opacity", 1) == 0
        and w.width > 0
        and w.height > 0
        and _reachable(w)
    ]


class _Result:
    blockers = None
    errors = None


RESULT = _Result()


class TestHiddenTouchBlockers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        RESULT.blockers = None
        RESULT.errors = []
        cls.app = MusicApp()

        def check_ready(dt):
            if not getattr(cls.app, "_splash_completed", False):
                Clock.schedule_once(check_ready, 0.1)
                return
            Clock.schedule_once(cls._audit, 0.1)

        Clock.schedule_once(check_ready, 0.2)
        cls.app.run()

    @classmethod
    def _audit(cls, dt):
        try:
            sm = cls.app.root.ids.screen_manager
            sm.transition = NoTransition()
            for name in SCREEN_NAMES:
                try:
                    sm.get_screen(name)
                except Exception as exc:
                    RESULT.errors.append((name, str(exc)))
            cls.app.home_loading = False
            cls.app.search_state = "results"
            cls.app.search_loading = False
            cls.app.album_loading = False
            cls.app.podcasts_loading = False
            cls.app.lyrics_loading = False
            RESULT.blockers = [
                f"{type(w).__name__}#{getattr(w, 'id', '') or '-'} "
                f"size={tuple(w.size)} parent={type(w.parent).__name__}"
                for w in find_blockers(cls.app.root)
            ]
        finally:
            try:
                cls.app.stop()
            except Exception:
                pass

    def test_all_lazy_screens_build(self):
        self.assertEqual(RESULT.errors, [], f"lazy screen build errors: {RESULT.errors}")

    def test_no_hidden_blockers(self):
        self.assertIsNotNone(RESULT.blockers, "the audit did not run")
        self.assertEqual(
            RESULT.blockers, [],
            "hidden disabled widgets must not keep a touch-blocking area: " + ", ".join(RESULT.blockers),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
