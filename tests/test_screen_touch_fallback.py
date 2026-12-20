"""Regression test for the P0 crash-on-every-tap (device-verified 2026-12-02).

The app died with `TypeError: dispatch_recycled_row_tap() missing 1 required
positional argument: 'recycle_view_ids'` on the first tap of any patched screen,
because `views/screens.py` declared a fourth parameter that the call site never
passed. The exception was raised inside `ScreenManager.on_touch_up`'s dispatch
chain, so it escaped every UI-level handler, aborted the Kivy mainloop and
terminated the process (ApplicationExitInfo `EXIT_SELF status=255`).

This suite must fail if the signature and the call site ever drift apart again,
and it exercises the fallback through a real ScreenManager touch dispatch so the
module-level monkey-patch is actually executed.

See docs/planning/P0_SCREEN_TOUCH_CRASH_2026-12-02.md.
"""

import inspect
import os
import sys
import threading
import time
import unittest

os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_HEADLESS"] = "1"

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, project_root)
os.chdir(project_root)

from kivy.metrics import dp
from kivy.uix.screenmanager import ScreenManager
from kivy.uix.widget import Widget
from kivymd.app import MDApp

import views.screens as screens_module
from views.screens import _hidden_in_tree, dispatch_recycled_row_tap

PATCHED_SCREEN_NAMES = (
    "LibraryScreen",
    "SearchScreen",
    "PlaylistScreen",
    "FavoritesScreen",
    "RecentlyPlayedScreen",
    "AlbumScreen",
    "ArtistScreen",
    "BrowseScreen",
    "PodcastsScreen",
    "MoodScreen",
    "HomeScreen",
)


class DummyTouch:
    """Minimal Kivy MotionEvent stand-in that satisfies Widget touch dispatch."""

    def __init__(self, x, y, time_start=None):
        self.pos = (x, y)
        self.x = x
        self.y = y
        self.ox = x
        self.oy = y
        self.ud = {}
        self.uid = id(self)
        self.grab_current = None
        self.grab_list = []
        self.device = "mouse"
        self.button = "left"
        self.is_touch = True
        self.is_double_tap = False
        self.is_triple_tap = False
        self.is_mouse_scrolling = False
        self.time_start = time.time() if time_start is None else time_start
        self.time_end = self.time_start

    def push(self):
        pass

    def pop(self):
        pass

    def grab(self, widget):
        self.grab_list.append(widget)
        self.grab_current = widget

    def ungrab(self, widget):
        if widget in self.grab_list:
            self.grab_list.remove(widget)
        self.grab_current = self.grab_list[-1] if self.grab_list else None

    def move(self, x, y):
        self.pos = (x, y)
        self.x = x
        self.y = y

    def apply_transform_2d(self, transform):
        """Kivy transforms the touch into widget-local space before collision tests.

        Every screen in this suite sits at the window origin with no scaling, so
        the window-to-local transform is the identity. Returning ``self`` keeps
        the test focused on the fallback contract instead of Kivy's transform
        stack, which the real MotionEvent exercises on device.
        """
        return self


class ReleaseProbe(Widget):
    """Plain widget exposing `on_release` without ButtonBehavior's own dispatch."""

    __events__ = ("on_release",)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.release_count = 0

    def on_release(self):
        self.release_count += 1


def _make_screen(name):
    screen_cls = getattr(screens_module, name)
    screen = screen_cls()
    screen.size = (400, 400)
    screen.pos = (0, 0)
    return screen


class _HarnessApp(MDApp):
    """Minimal KivyMD app so `MDScreen` can build its themed properties headless."""

    def build(self):
        return Widget()


class TestScreenTouchFallback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _HarnessApp()
        cls.app.root = cls.app.build()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.app.stop()
        except Exception:
            pass

    # ------------------------------------------------ the actual P0 contract
    def test_signature_matches_call_site_arity(self):
        """The 2026-12-02 crash: a 4-arg signature called with 3 args."""
        params = inspect.signature(dispatch_recycled_row_tap).parameters
        self.assertEqual(
            len(params),
            3,
            "dispatch_recycled_row_tap must take exactly (screen, touch, start); "
            "the extra recycle_view_ids parameter was removed in the P0 fix. "
            "If a parameter is re-added, update views/screens.py:190 to pass it.",
        )
        self.assertEqual(
            list(params),
            ["screen", "touch", "start"],
            "Parameter names are part of the documented contract.",
        )

    def test_every_patched_screen_installs_both_handlers(self):
        for name in PATCHED_SCREEN_NAMES:
            cls = getattr(screens_module, name)
            self.assertIs(
                cls.on_touch_down,
                screens_module._screen_touch_down,
                f"{name}.on_touch_down is not the screen-level fallback",
            )
            self.assertIs(
                cls.on_touch_up,
                screens_module._screen_touch_up,
                f"{name}.on_touch_up is not the screen-level fallback",
            )

    # ------------------------------------------------ dispatch does not raise
    def test_tap_on_patched_screen_does_not_raise(self):
        """This is the exact path that killed the process on device."""
        for name in PATCHED_SCREEN_NAMES:
            with self.subTest(screen=name):
                screen = _make_screen(name)
                manager = ScreenManager()
                manager.add_widget(screen)
                touch = DummyTouch(100, 100)
                screen.dispatch("on_touch_down", touch)
                screen.dispatch("on_touch_up", touch)
                manager.remove_widget(screen)

    def test_drag_beyond_threshold_is_not_a_tap(self):
        screen = _make_screen("LibraryScreen")
        manager = ScreenManager()
        manager.add_widget(screen)
        probe = ReleaseProbe(pos=(50, 50), size=(100, 100))
        screen.add_widget(probe)

        touch = DummyTouch(100, 100)
        screen.dispatch("on_touch_down", touch)
        touch.move(100, 100 - dp(25))
        screen.dispatch("on_touch_up", touch)

        self.assertEqual(probe.release_count, 0, "a vertical drag must not count as a row tap")
        manager.remove_widget(screen)

    # ------------------------------------------------ the fallback still works
    def test_swallowed_tap_dispatches_release_once(self):
        """Rows inside nested ScrollViews lose on_touch_up; the fallback restores it."""
        screen = _make_screen("LibraryScreen")
        manager = ScreenManager()
        manager.add_widget(screen)
        probe = ReleaseProbe(pos=(50, 50), size=(100, 100))
        screen.add_widget(probe)

        touch = DummyTouch(100, 100)
        screen.dispatch("on_touch_down", touch)
        screen.dispatch("on_touch_up", touch)

        self.assertEqual(probe.release_count, 1, "the screen fallback must fire exactly one release")
        manager.remove_widget(screen)

    def test_no_fallback_when_touch_never_started_on_screen(self):
        screen = _make_screen("LibraryScreen")
        manager = ScreenManager()
        manager.add_widget(screen)
        probe = ReleaseProbe(pos=(50, 50), size=(100, 100))
        screen.add_widget(probe)

        touch = DummyTouch(100, 100)
        # Deliberately skip on_touch_down so `_row_tap_start` stays None.
        screen.dispatch("on_touch_up", touch)

        self.assertEqual(probe.release_count, 0)
        manager.remove_widget(screen)

    # ------------------------------------------------ release bookkeeping
    def test_normal_tap_dispatches_release_exactly_once(self):
        """A normal tap must not be replayed by the fallback.

        `_last_release_time` used to be stamped with `time.monotonic()` while
        the fallback compares it against `touch.time_start` (Kivy's wall
        clock), so the duplicate guard was always false and every tap fired
        `on_release` twice.
        """
        from kivymd.uix.card import MDCard

        import views.components  # noqa: F401  installs the touch-feedback patch

        screen = _make_screen("LibraryScreen")
        manager = ScreenManager()
        manager.add_widget(screen)
        card = MDCard(pos=(50, 50), size=(100, 100))
        releases = []
        card.bind(on_release=lambda *_: releases.append(1))
        screen.add_widget(card)

        touch = DummyTouch(100, 100)
        screen.dispatch("on_touch_down", touch)
        self.assertIs(touch.grab_current, card, "MDCard must own the gesture")
        screen.dispatch("on_touch_up", touch)

        self.assertEqual(len(releases), 1, "a normal tap must release exactly once")
        manager.remove_widget(screen)

    def test_parent_grabbed_touch_still_dispatches_release(self):
        """A ScrollView that grabs the gesture must not defeat the fallback.

        Stamping `_last_release_time` on every touch-up made the fallback think
        the row had already released, so taps inside nested scroll views were
        silently dropped on device (2026-12-02).
        """
        from kivymd.uix.card import MDCard

        import views.components  # noqa: F401  installs the touch-feedback patch

        screen = _make_screen("LibraryScreen")
        manager = ScreenManager()
        manager.add_widget(screen)
        card = MDCard(pos=(50, 50), size=(100, 100))
        releases = []
        card.bind(on_release=lambda *_: releases.append(1))
        screen.add_widget(card)

        touch = DummyTouch(100, 100)
        screen.dispatch("on_touch_down", touch)
        self.assertIs(touch.grab_current, card)
        touch.grab(Widget())  # parent ScrollView takes over the gesture
        screen.dispatch("on_touch_up", touch)

        self.assertEqual(len(releases), 1, "the screen fallback must restore the swallowed tap")
        manager.remove_widget(screen)

    def test_hidden_view_row_does_not_steal_card_tap(self):
        """A collapsed/opacity-0 container's rows must not win the fallback.

        2026-12-04 device regression: tapping the Library Favorites card
        played a track instead of opening Favorites because the hidden Songs
        view keeps its recycled rows at real positions, and the screen fallback
        used screen coordinates against those rows' parent-local bounds.
        """
        screen = _make_screen("LibraryScreen")
        manager = ScreenManager()
        manager.size = (400, 400)
        manager.add_widget(screen)
        hidden = Widget(pos=(0, 0), size=(400, 400))
        hidden.disabled = True
        hidden.opacity = 0
        hidden.height = 0
        screen.add_widget(hidden)
        row = ReleaseProbe(pos=(0, 0), size=(400, 400))
        hidden.add_widget(row)

        card = ReleaseProbe(pos=(50, 300), size=(100, 100))
        screen.add_widget(card)

        touch = DummyTouch(100, 350)
        screen.dispatch("on_touch_down", touch)
        screen.dispatch("on_touch_up", touch)

        self.assertEqual(row.release_count, 0, "a hidden row must never be dispatched")
        self.assertEqual(card.release_count, 1, "the visible card must receive the tap")
        manager.remove_widget(screen)

    def test_parent_space_transform_picks_visible_card(self):
        """The fallback transforms window coords into each candidate's parent space."""
        screen = _make_screen("LibraryScreen")
        manager = ScreenManager()
        manager.size = (400, 400)
        manager.add_widget(screen)
        from kivy.uix.relativelayout import RelativeLayout

        offset = RelativeLayout(pos=(100, 200), size=(300, 200))
        screen.add_widget(offset)
        card = ReleaseProbe(pos=(50, 50), size=(100, 100))
        offset.add_widget(card)

        # Window/screen point (200, 300) -> offset-local (100, 100) -> card-local (50, 50).
        touch = DummyTouch(200, 300)
        screen.dispatch("on_touch_down", touch)
        screen.dispatch("on_touch_up", touch)

        self.assertEqual(card.release_count, 1, "offset containers must not break the fallback")
        manager.remove_widget(screen)

    def test_embedded_list_fallback_is_not_replayed_by_screen(self):
        """The embedded-list fallback and the screen fallback must agree.

        `EmbeddedRecycleView.on_scroll_start` returns False, so its rows never
        grab the touch and the RV dispatches `on_release` itself. The screen
        fallback then used to dispatch it a second time because the row had no
        `last_touch` to stamp `_last_release_time` from (double playback).
        """
        from kivymd.uix.card import MDCard

        import views.components  # noqa: F401  installs the touch-feedback patch
        from views.components import EmbeddedRecycleView

        screen = _make_screen("LibraryScreen")
        manager = ScreenManager()
        manager.add_widget(screen)
        rv = EmbeddedRecycleView(pos=(0, 0), size=(300, 300))
        screen.add_widget(rv)
        row = MDCard(pos=(0, 0), size=(100, 100))
        row.track_obj = object()
        releases = []
        row.bind(on_release=lambda *_: releases.append(1))
        rv.add_widget(row)

        touch = DummyTouch(50, 50)
        screen.dispatch("on_touch_down", touch)
        screen.dispatch("on_touch_up", touch)

        self.assertEqual(len(releases), 1, "a row tap must play exactly once")
        manager.remove_widget(screen)

    def test_search_lists_use_embedded_recycleview(self):
        """SearchScreen lists inside MDScrollView must use EmbeddedRecycleView."""
        kv_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "views", "screens", "search.kv",
        )
        with open(kv_path, encoding="utf-8") as fh:
            kv = fh.read()
        for list_id in ("search_history_list", "search_suggestions_list", "search_results_list"):
            idx = kv.index(f"id: {list_id}")
            block = kv[max(0, idx - 80):idx]
            self.assertIn("EmbeddedRecycleView:", block, f"{list_id} must use EmbeddedRecycleView")

    # ------------------------------------------------ parent-walk freeze guard
    def test_hidden_in_tree_self_parent_chain_terminates(self):
        """Kivy's Window.parent is Window: an off-root parent chain must not spin."""
        class _Node:
            disabled = False
            opacity = 1.0
            width = 100
            height = 100

            def __init__(self, parent=None):
                self.parent = parent

        window = _Node()
        window.parent = window  # mirrors WindowSDL.parent is WindowSDL
        view = _Node(parent=window)  # widget attached directly under Window
        root = _Node()
        result = []
        worker = threading.Thread(
            target=lambda: result.append(_hidden_in_tree(view, root)), daemon=True
        )
        worker.start()
        worker.join(2.0)
        self.assertFalse(
            worker.is_alive(),
            "_hidden_in_tree must terminate on a self-parent chain (Window.parent is Window)",
        )
        self.assertEqual(result, [False])
        hidden = _Node(parent=window)
        hidden.disabled = True
        self.assertTrue(_hidden_in_tree(hidden, root))

    def test_tap_fallback_ignores_widgets_outside_screen_subtree(self):
        """screen.walk() must stay restricted to the screen, not root siblings."""
        screen = _make_screen("LibraryScreen")
        manager = ScreenManager()
        manager.size = (400, 400)
        manager.add_widget(screen)

        root = Widget(size=(400, 400))
        root.add_widget(manager)
        sibling = Widget(pos=(0, 0), size=(400, 400))
        outside_probe = ReleaseProbe(pos=(50, 50), size=(100, 100))
        sibling.add_widget(outside_probe)
        root.add_widget(sibling)  # root.children = [sibling, manager]

        touch = DummyTouch(100, 100)
        screen.dispatch("on_touch_down", touch)
        screen.dispatch("on_touch_up", touch)

        self.assertEqual(
            outside_probe.release_count, 0,
            "fallback must not walk into root siblings outside the screen subtree",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
