"""Wave 5 regression suite for OI-067, OI-068, and OI-069.

Verifies every Wave 5 fix with real widgets, Clock state, and boundary mocks:
- OI-067: Search pill hint clears on focus/text; SystemUiBridge keeps public APIs + ADJUST_NOTHING
- OI-068: AudioEngine pause() unschedules _update & suppresses paused ticks; bootstrap skips eager 16-screen prewarm unless opted in
- OI-069: clear_press_feedback clears real KivyMD 2.0 M3CommonRipple state; SleeveFanWidget updates canvas synchronously on move; Android UI scheduler wraps Runnable cleanly; consolidated_device_pass CLI path disambiguation

Run: ``python tests/test_wave5_regressions.py`` or ``pytest tests/test_wave5_regressions.py``
"""

import os
import sys
import tempfile
import time
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")
os.environ.setdefault("KIVY_NO_ARGS", "1")

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO_ROOT)
os.chdir(REPO_ROOT)

from kivy.clock import Clock  # noqa: E402
from kivy.graphics import Translate  # noqa: E402


def _ensure_mdapp():
    from kivymd.app import MDApp

    app = MDApp.get_running_app()
    if app is None:
        app = MDApp()
    if not hasattr(app, "search_placeholder"):
        app.search_placeholder = "Search for songs..."
    if not hasattr(app, "font_for_text"):
        app.font_for_text = lambda text="": "Roboto"
    if not hasattr(app, "active_search_provider"):
        app.active_search_provider = "all"
    if not hasattr(app, "show_ai_songs"):
        app.show_ai_songs = False
    if not hasattr(app, "search_history_visible"):
        app.search_history_visible = False
    if not hasattr(app, "search_is_loading"):
        app.search_is_loading = False
    if not hasattr(app, "search_status_text"):
        app.search_status_text = ""
    if not hasattr(app, "search_history"):
        app.search_history = []
    if not hasattr(app, "search_results"):
        app.search_results = []
    return app


def test_wave5_oi067_search_hint_hides_on_focus_and_text():
    from main import MusicApp

    app = MusicApp()
    root = app.build()
    app.root = root
    sm = root.ids["screen_manager"]
    screen = sm.get_screen("search")
    search_input = screen.ids["search_input"]
    hint = next(
        c for c in search_input.children if c.__class__.__name__ == "MDTextFieldHintText"
    )
    assert hint.text == app.search_placeholder

    search_input.focus = True
    Clock.tick()
    assert hint.text == "", f"Hint remained visible while focused: {hint.text!r}"
    assert list(hint.text_color_focus) == [0, 0, 0, 0]

    search_input.text = "Kesariya"
    search_input.focus = False
    Clock.tick()
    assert hint.text == "", f"Hint remained visible with text: {hint.text!r}"

    search_input.text = ""
    Clock.tick()
    assert hint.text == app.search_placeholder


def test_wave5_oi067_system_ui_bridge_java_preserves_apis_and_adjust_nothing():
    java_path = os.path.join(REPO_ROOT, "android_src", "org", "shivam", "music", "SystemUiBridge.java")
    with open(java_path, encoding="utf-8") as fh:
        src = fh.read()

    for api in (
        "applyEdgeToEdge(",
        "applyEdgeToEdgeSplit(",
        "reapplyLastPolicy(",
        "getSystemBarInsetsPx(",
    ):
        assert api in src, f"Missing preserved SystemUiBridge API: {api}"
    assert "SOFT_INPUT_ADJUST_NOTHING" in src
    assert "decor.invalidate()" in src
    assert "->" not in src, "Avoid Java 8 lambda syntax in p4a Java bridge"
    assert src.count("{") == src.count("}"), "Unbalanced braces in SystemUiBridge.java"


def test_wave5_oi068_audio_engine_pause_unschedules_and_suppresses_ticks():
    from services.audio_engine import AudioEngine

    engine = AudioEngine()
    ticks = []
    engine.on_time_update = lambda el, dur: ticks.append((el, dur))

    fake_player = MagicMock()
    fake_player.length = 120.0
    fake_player.state = "play"
    fake_player.get_pos.return_value = 10.0
    engine.player = fake_player
    engine._using_pcm_pipeline = False
    engine.paused = False
    engine.duration = 120.0
    engine.elapsed = 10.0
    engine.last_tick = 1000.0

    try:
        Clock.unschedule(engine._update)
        Clock.schedule_interval(engine._update, 1.0 / 30.0)
        assert any(ev.callback == engine._update for ev in Clock.get_events())

        engine.pause()
        assert engine.paused is True
        assert not any(ev.callback == engine._update for ev in Clock.get_events())

        ticks.clear()
        engine._update(0.03)
        assert ticks == [], f"_update emitted ticks while paused: {ticks}"

        engine.seek(42.0)
        assert engine.elapsed == 42.0
        assert len(ticks) == 1
        assert not any(ev.callback == engine._update for ev in Clock.get_events())

        engine.unpause()
        engine.unpause()
        scheduled = [ev for ev in Clock.get_events() if ev.callback == engine._update]
        assert len(scheduled) == 1, f"Expected 1 _update event, found {len(scheduled)}"

        ticks.clear()
        fake_player.get_pos.return_value = 43.0
        with patch("services.audio_engine.time.time", return_value=engine.last_tick + 0.03):
            engine._update(0.03)
        assert len(ticks) == 1
    finally:
        Clock.unschedule(engine._update)


def test_wave5_oi068_bootstrap_lazy_prewarm_skips_cold_screens_by_default():
    from app_core.bootstrap import AppBootstrap

    class _DummySM:
        current = "splash"
        transition = None

        def has_screen(self, name):
            return name in ("home", "library", "search", "player", "lyrics")

    class _Ids(dict):
        __getattr__ = dict.__getitem__

    def _run_finish(headless_val: str, eager_val):
        scheduled_idle = []
        app = SimpleNamespace(
            root=SimpleNamespace(ids=_Ids(screen_manager=_DummySM())),
            home_loading=True,
            _home_db_ready=(headless_val != "1"),
            _home_visible=(headless_val != "1"),
            _splash_completed=False,
            splash_completed=False,
            home_snapshot_restored=False,
            populate_home_screen_data=lambda: None,
            _stage_1_populate_home=lambda dt: None,
            load_search_history_from_db=lambda: None,
            _stage_3_apply_initial_theme=lambda dt: None,
            _stage_4_background_tasks=lambda dt: None,
            sync_nav_bar=lambda name: None,
            refresh_cache_size=lambda: None,
            playback_ui=SimpleNamespace(prewarm_queue_sheet=lambda: None),
            catalog=SimpleNamespace(apply_persisted_home_snapshot=lambda dt: None, force_home_layout=lambda: None),
        )
        boot = AppBootstrap(app)
        env_patch = {"KIVY_HEADLESS": headless_val}
        if eager_val is not None:
            env_patch["MELODIFY_EAGER_PREWARM"] = eager_val
        with (
            patch.dict(os.environ, env_patch, clear=False),
            patch("app_core.bootstrap.Clock.schedule_once", side_effect=lambda cb, dt=0: scheduled_idle.append((cb, dt))),
        ):
            if eager_val is None:
                os.environ.pop("MELODIFY_EAGER_PREWARM", None)
            if headless_val == "1":
                boot.start_warmup_pipeline()
            else:
                boot._finish_home_loading(0)
        return boot, scheduled_idle

    for headless_mode in ("1", "0"):
        boot, scheduled = _run_finish(headless_mode, None)
        assert not any(cb == boot.start_idle_prewarming for cb, _ in scheduled), (
            f"start_idle_prewarming unexpectedly scheduled in headless={headless_mode} without opt-in"
        )
        boot_eager, scheduled_eager = _run_finish(headless_mode, "1")
        assert any(cb == boot_eager.start_idle_prewarming for cb, _ in scheduled_eager), (
            f"MELODIFY_EAGER_PREWARM=1 failed to schedule start_idle_prewarming in headless={headless_mode}"
        )


def test_wave5_oi069_clear_press_feedback_clears_real_m3_navigation_item_ripple():
    from kivymd.uix.navigationbar import MDNavigationItem
    from utils.interaction_state import clear_press_feedback

    _ensure_mdapp()
    item = MDNavigationItem(size_hint=(None, None), size=(120, 80))
    item.start_ripple()
    assert item._doing_ripple is True
    assert item._anim_state in ("start", "hold")
    assert item._event is not None

    clear_press_feedback(item)
    assert item._event is None
    assert item._anim_state == "off"
    assert item._doing_ripple is False
    assert item._force_exit is False
    assert not item.active_canvas.get_group("m3_ripple_behavior")


def test_wave5_oi069_sleeve_fan_widget_rebuilds_synchronously_on_pos_change():
    from views.components import SleeveFanWidget

    fan = SleeveFanWidget(slots=3, size_hint=(None, None), size=(132, 96), pos=(10, 20))
    # Immediately populated because size is valid on init
    rot_before = [ins for ins in fan.canvas.children if hasattr(ins, "origin")]
    assert rot_before, "Expected Rotate instructions on SleeveFanWidget canvas"
    origins_before = [(ins.origin[0], ins.origin[1]) for ins in rot_before]
    assert all(abs(ox - fan.center_x) <= 64 and abs(oy - fan.center_y) < 1.0 for ox, oy in origins_before)

    # Moving widget without Clock.tick() must update origins synchronously (0-frame lag)
    fan.pos = (240, 560)
    rot_after = [ins for ins in fan.canvas.children if hasattr(ins, "origin")]
    origins_after = [(ins.origin[0], ins.origin[1]) for ins in rot_after]
    assert origins_after != origins_before
    assert all(abs(oy - 608.0) < 1.0 for _, oy in origins_after), f"Expected cy=608, got {origins_after}"
    assert not any(isinstance(ins, Translate) for ins in rot_after)


def test_wave5_oi069_android_ui_scheduler_uses_java_runnable():
    import services.android_system_state as ast_mod

    dispatched = []
    ran = []

    class _FakeActivity:
        def runOnUiThread(self, runnable):
            dispatched.append(runnable)

    class _FakePythonActivity:
        mActivity = _FakeActivity()

    class _FakePythonJavaClass:
        pass

    fake_jnius = ModuleType("jnius")
    fake_jnius.PythonJavaClass = _FakePythonJavaClass
    fake_jnius.java_method = lambda sig: (lambda fn: fn)
    fake_jnius.autoclass = lambda name: _FakePythonActivity if "PythonActivity" in name else MagicMock()

    old_cls = ast_mod._RUNNABLE_CLS
    ast_mod._RUNNABLE_CLS = None
    try:
        with patch.dict(sys.modules, {"jnius": fake_jnius}):
            ast_mod.AndroidSystemState._android_ui_scheduler(lambda: ran.append("ok"))
        assert len(dispatched) == 1
        wrapper = dispatched[0]
        assert isinstance(wrapper, _FakePythonJavaClass)
        assert wrapper in ast_mod._ACTIVE_RUNNABLES
        wrapper.run()
        assert ran == ["ok"]
        assert wrapper not in ast_mod._ACTIVE_RUNNABLES
    finally:
        ast_mod._RUNNABLE_CLS = old_cls
        ast_mod._ACTIVE_RUNNABLES.clear()


def test_wave5_consolidated_device_pass_cli_paths():
    from tools.consolidated_device_pass import _resolve_cli_paths

    assert _resolve_cli_paths(["docs/device_pass/wave5"]) == (None, "docs/device_pass/wave5")
    assert _resolve_cli_paths(["build/melodify.apk", "docs/device_pass/wave5"]) == (
        "build/melodify.apk",
        "docs/device_pass/wave5",
    )
    assert _resolve_cli_paths(["docs/device_pass/wave5", "build/melodify.apk"]) == (
        "build/melodify.apk",
        "docs/device_pass/wave5",
    )
    assert _resolve_cli_paths([]) == (None, "docs/device_pass/final")


def test_wave5_activity_telemetry_stall_watchdog_captures_stack():
    from services.activity_telemetry import ActivityTelemetry

    with tempfile.TemporaryDirectory() as tmp:
        tel = ActivityTelemetry(base_dir=tmp)
        tel._heartbeat_installed = True
        tel._app_paused = False
        tel._heartbeat_mono = time.monotonic() - 4.0
        bridge_calls = []
        tel._platform_bridge = SimpleNamespace(
            record=lambda cat, evt, attrs=None, origin="": bridge_calls.append((cat, evt, attrs))
        )
        paths = tel._paths()
        tel._check_main_thread_stall(paths)
        assert len(bridge_calls) == 1
        cat, evt, attrs = bridge_calls[0]
        assert cat == "sdl_watchdog" and evt == "main_thread_stall"
        assert attrs["stalled_seconds"] >= 3.5
        assert "stack" in attrs and attrs["stack"].strip()
        assert os.path.exists(paths["errors"])
        tel.set_app_paused(True)
        tel._heartbeat_mono = time.monotonic() - 10.0
        tel._last_stall_dump_mono = 0.0
        tel._check_main_thread_stall(paths)
        assert len(bridge_calls) == 1, "Watchdog must stay silent while app is paused"


def main() -> int:
    tests = [
        test_wave5_oi067_search_hint_hides_on_focus_and_text,
        test_wave5_oi067_system_ui_bridge_java_preserves_apis_and_adjust_nothing,
        test_wave5_oi068_audio_engine_pause_unschedules_and_suppresses_ticks,
        test_wave5_oi068_bootstrap_lazy_prewarm_skips_cold_screens_by_default,
        test_wave5_oi069_clear_press_feedback_clears_real_m3_navigation_item_ripple,
        test_wave5_oi069_sleeve_fan_widget_rebuilds_synchronously_on_pos_change,
        test_wave5_oi069_android_ui_scheduler_uses_java_runnable,
        test_wave5_consolidated_device_pass_cli_paths,
        test_wave5_activity_telemetry_stall_watchdog_captures_stack,
    ]
    failures = 0
    for fn in tests:
        try:
            fn()
            print(f"  [PASS] {fn.__name__}")
        except Exception as exc:
            failures += 1
            print(f"  [FAIL] {fn.__name__}: {exc}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
