"""Telemetry coverage contract: every explicit AND implicit action is recorded.

Context (2026-12-02 audit)
--------------------------
The device event log contained **zero** ``user_action`` rows even though the app
was tapped repeatedly, and the headless probe showed why:

    PATCH_APPLIED: False
    MODULE_FLAG: False

``ActivityTelemetry._install_dispatch_hook`` tried to replace
``EventDispatcher.dispatch``.  ``EventDispatcher`` is a Cython extension type,
so the assignment raises and the surrounding ``except Exception: pass`` hid it.
The only working capture was the patch of five KivyMD classes in
``views/components.py``, so taps on anything else were invisible.

The replacement hook binds to ``Window.on_touch_down/move/up`` (public Kivy
event API, pure-Python Window) and resolves the tapped widget once per gesture
by walking the widget tree.  That covers every widget class, including plain
``Widget``/``ButtonBehavior`` and KV-defined classes.

This suite locks that contract and the KV handler census so new UI cannot ship
without telemetry:

* every ``app.<method>()`` KV handler is wrapped by ``install_app_action_hook``
* every ``app.<controller>.<method>()`` handler is instrumented at the source
* every remaining handler still resolves an explicit tap/swipe event
* a synthesized tap and swipe produce ``user_action`` rows
* playback domain events are emitted by the controller itself
"""

import os
import re
import sys
import unittest

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_NO_ARGS", "1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kivy.uix.button import Button
from kivy.uix.widget import Widget

from services.activity_telemetry import (
    INSTRUMENTED_CONTROLLER_METHODS,
    get_activity_telemetry,
    install_app_action_hook,
)

KV_ROOT = os.path.join(ROOT, "views")

# Locked census of KV event handlers (220 handler lines on 2026-12-02).
# If this changes, review the new handler: either wrap it with an ``app.<method>``
# call, instrument the controller method, or confirm the Window tap hook is the
# only telemetry it needs, then update this table.
CENSUS = {
    # OI-020/DEC-025: removed 3 provider-chip `set_search_provider` handlers and
    # the Search Spotify button; added `on_focus: app.on_search_focus_change` and
    # `on_release: app.show_search_filter_dialog`. All are `app.<method>()`
    # handlers, so install_app_action_hook still covers every one of them.
    "app_method": 182,
    "controller_method": 12,
    "root_method": 3,
    "expression": 20,
}

_HANDLER_RE = re.compile(r"^\s*on_[a-z_]+\s*:\s*(.+?)\s*$")
_APP_METHOD_RE = re.compile(r"^app\.([A-Za-z_]\w*)\s*\(")
_CONTROLLER_RE = re.compile(r"^app\.([A-Za-z_]\w*)\.([A-Za-z_]\w*)\s*\(")
_ROOT_RE = re.compile(r"^(root|self)\.")
_APP_CALL_ANYWHERE_RE = re.compile(r"\bapp\.([A-Za-z_]\w*)\s*\(")


def _iter_kv_lines():
    for dirpath, _dirs, files in os.walk(KV_ROOT):
        for filename in sorted(files):
            if not filename.endswith(".kv"):
                continue
            path = os.path.join(dirpath, filename)
            with open(path, encoding="utf-8", errors="replace") as fh:
                for lineno, line in enumerate(fh, 1):
                    yield os.path.relpath(path, ROOT), lineno, line


def classify_kv_handlers():
    """Bucket every KV handler by the mechanism that records it."""
    buckets = {key: [] for key in CENSUS}
    unclassified = []
    for relpath, lineno, line in _iter_kv_lines():
        match = _HANDLER_RE.match(line)
        if not match:
            continue
        expr = match.group(1).strip()
        where = f"{relpath}:{lineno} {expr}"
        if _APP_METHOD_RE.match(expr):
            buckets["app_method"].append((where, _APP_METHOD_RE.match(expr).group(1)))
        elif _CONTROLLER_RE.match(expr):
            obj, method = _CONTROLLER_RE.match(expr).groups()
            buckets["controller_method"].append((where, f"{obj}.{method}"))
        elif _ROOT_RE.match(expr):
            buckets["root_method"].append((where, ""))
        else:
            called = _APP_CALL_ANYWHERE_RE.findall(expr)
            if called:
                buckets["expression"].append((where, called[0]))
            else:
                unclassified.append(where)
    return buckets, unclassified


class DummyTouch:
    """Minimal MotionEvent shape used by the window hook."""

    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.pos = (x, y)
        self.ud = {}
        self.is_touch = True
        self.grab_current = None
        self.is_mouse_scrolling = False

    def move_to(self, x, y):
        self.x = x
        self.y = y
        self.pos = (x, y)

    def grab(self, widget):
        self.grab_current = widget

    def ungrab(self, widget):
        if self.grab_current is widget:
            self.grab_current = None


def _events():
    return get_activity_telemetry().snapshot(limit=800)["events"]


class TestKvHandlerCoverage(unittest.TestCase):
    def test_census_matches_locked_totals(self):
        buckets, unclassified = classify_kv_handlers()
        actual = {key: len(items) for key, items in buckets.items()}
        self.assertEqual(
            actual,
            CENSUS,
            "KV handler census changed. A new UI handler may be invisible to "
            "telemetry. Update CENSUS only after confirming the handler is "
            "covered:\n" + "\n".join(
                f"  {key}: {len(items)} (expected {CENSUS[key]})"
                for key, items in buckets.items()
            ),
        )
        self.assertEqual(
            unclassified, [], f"KV handlers with no telemetry path: {unclassified}"
        )

    def test_controller_handlers_are_instrumented_at_source(self):
        buckets, _ = classify_kv_handlers()
        missing = [
            where
            for where, target in buckets["controller_method"]
            if target not in INSTRUMENTED_CONTROLLER_METHODS
        ]
        self.assertEqual(
            missing,
            [],
            "These KV handlers call a controller directly, bypassing the app "
            "wrapper, and their method is not in "
            "INSTRUMENTED_CONTROLLER_METHODS:\n" + "\n".join(missing),
        )

    def test_expression_handlers_call_a_wrapped_app_method(self):
        buckets, _ = classify_kv_handlers()
        for where, method in buckets["expression"]:
            self.assertTrue(
                method.startswith(("play_", "open_", "show_", "perform_", "toggle_")),
                f"{where} calls app.{method}() but no telemetry wrapper is known",
            )

    def test_app_method_hook_wraps_dummy_app(self):
        import tempfile

        with tempfile.TemporaryDirectory() as kv_dir:
            with open(os.path.join(kv_dir, "dummy.kv"), "w", encoding="utf-8") as fh:
                fh.write("MDIconButton:\n    on_release: app.do_thing()\n")

            class DummyApp:
                def do_thing(self):
                    return "ok"

            app = DummyApp()
            telemetry = get_activity_telemetry()
            telemetry.set_enabled(True)
            count = install_app_action_hook(app, kv_dir=kv_dir)
            self.assertEqual(count, 1)
            self.assertEqual(app.do_thing(), "ok")
            names = [e["name"] for e in _events()]
            self.assertIn("app.do_thing", names)


class TestWindowTouchHook(unittest.TestCase):
    def setUp(self):
        from kivy.core.window import Window

        self.window = Window
        self.tel = get_activity_telemetry()
        # Ensure the hook is installed even if another suite started with an
        # older telemetry module state.
        self.tel.set_enabled(True)
        self.tel._install_touch_hook()

        self.root = Widget(pos=(0, 0), size=(400, 400))
        self.button = Button(text="Play", pos=(10, 10), size=(100, 40))
        self.root.add_widget(self.button)
        self.window.add_widget(self.root)

    def tearDown(self):
        try:
            self.window.remove_widget(self.root)
        except Exception:
            pass

    def test_hook_is_installed(self):
        self.assertTrue(self.tel.touch_hook_active, self.tel.touch_hook_error)
        self.assertEqual(self.tel.touch_hook_error, "")

    def test_deepest_widget_resolution(self):
        picked = self.tel._deepest_widget(self.root, 50, 30)
        self.assertIs(picked, self.button, "hit-testing must pick the topmost child")
        self.assertIsNone(
            self.tel._deepest_widget(self.root, -50, -50),
            "points outside the tree must not resolve to a widget",
        )

    def test_tap_records_user_action(self):
        touch = DummyTouch(50, 30)
        # Dispatch through the real Window event, not the handler directly, so
        # this test fails if the binding is missing or EventDispatcher rejects it.
        self.window.dispatch("on_touch_down", touch)
        self.window.dispatch("on_touch_up", touch)

        taps = [e for e in _events() if e["name"] in ("tap", "long_press")]
        self.assertTrue(taps, "a tap must produce a user_action event")
        latest = taps[-1]
        self.assertEqual(latest["category"], "user_action")
        self.assertEqual(latest["attrs"].get("widget"), "Button")
        self.assertEqual(latest["attrs"].get("text"), "Play")

    def test_drag_records_swipe_not_tap(self):
        before = len([e for e in _events() if e["name"] == "tap"])
        touch = DummyTouch(50, 30)
        self.window.dispatch("on_touch_down", touch)
        touch.move_to(50, 10)
        self.window.dispatch("on_touch_move", touch)
        self.window.dispatch("on_touch_up", touch)

        events = _events()
        taps_after = len([e for e in events if e["name"] == "tap"])
        self.assertEqual(taps_after, before, "a drag must not be reported as a tap")
        swipes = [e for e in events if e["name"] == "swipe"]
        self.assertTrue(swipes, "a drag must produce a swipe event")
        self.assertEqual(swipes[-1]["attrs"].get("direction"), "down")

    def test_touch_without_down_phase_is_ignored(self):
        before = len(_events())
        touch = DummyTouch(50, 30)
        self.window.dispatch("on_touch_up", touch)
        self.assertEqual(len(_events()), before, "orphan touch-up must not record")


class TestLogEventHelper(unittest.TestCase):
    """`log_event` must accept free-form attributes such as `name`."""

    def test_name_attribute_does_not_collide_with_parameter(self):
        from services.activity_telemetry import log_event

        log_event("library", "playlist_created", name="Road Trip", created=True)
        events = [e for e in _events() if e["name"] == "playlist_created"]
        self.assertTrue(events)
        self.assertEqual(events[-1]["attrs"].get("name"), "Road Trip")
        self.assertTrue(events[-1]["attrs"].get("created"))

    def test_db_activity_helper_accepts_name(self):
        from models.database import _activity_event

        _activity_event("library", "playlist_deleted", name="Road Trip", deleted=True)
        events = [e for e in _events() if e["name"] == "playlist_deleted"]
        self.assertTrue(events)
        self.assertEqual(events[-1]["attrs"].get("name"), "Road Trip")


class TestPlaybackDomainEvents(unittest.TestCase):
    """Playback state changes must be recorded at their source, not just via taps."""

    @classmethod
    def setUpClass(cls):
        from controllers.player_controller import PlayerController

        cls.controller = PlayerController()

    def test_shuffle_and_repeat_are_recorded(self):
        self.controller.toggle_shuffle()
        self.controller.cycle_repeat_mode()
        names = [e["name"] for e in _events()]
        self.assertIn("playback_shuffle", names)
        self.assertIn("playback_repeat", names)

    def test_loading_and_error_are_recorded(self):
        self.controller._on_audio_loading(True)
        self.controller._on_audio_error("Track is private or unavailable")
        events = _events()
        self.assertTrue(
            any(e["name"] == "playback_loading" and e["attrs"].get("loading") for e in events)
        )
        errors = [e for e in events if e["name"] == "playback_error"]
        self.assertTrue(errors)
        message = errors[-1]["attrs"].get("message", "")
        self.assertIn("unavailable", message, "the redacted error text must survive")
        self.assertNotIn("http", message.lower(), "signed URLs must never reach telemetry")

    def test_transport_methods_exist_and_are_covered(self):
        import inspect

        from controllers import player_controller as module

        source = inspect.getsource(module)
        for method in ("play", "toggle_play", "seek", "next_track", "prev_track", "toggle_favorite"):
            self.assertIn(f"def {method}(", source)
        self.assertIn('"playback"', source, "player_controller must emit playback events")


if __name__ == "__main__":
    unittest.main(verbosity=2)
