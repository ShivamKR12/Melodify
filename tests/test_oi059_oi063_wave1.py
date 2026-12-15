"""Wave 1 regression battery for OI-059..OI-063 (DEC-047).

Headless coverage for the code-proven half of the Wave 1 fixes:

* OI-059 - persisted-theme fast read, nav shell no longer gated on
  `home_loading`, library refresh out of the prewarm chain, prewarm yielding
  during a transition.
* OI-060 - the search pill field spans the whole card (state layer symmetry).
* OI-061 - per-screen status/nav bar policy and the split JNI bridge call.
* OI-062 - central sheet registry (`present_sheet`/`dispose_sheet`),
  orphaned-sheet detection, closed-sheet sweep and closing-state awareness.
* OI-063 - pause never paints the window black, DB flush off the Kivy thread,
  resume schedules a repaint + GL recycle.

Run: ``python tests/test_oi059_oi063_wave1.py``
"""

import os
import sqlite3
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")
# Match tests/run_all_tests.py: a direct `python tests/...` run must not inherit
# argv into Kivy's config parser.
os.environ.setdefault("KIVY_NO_ARGS", "1")

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO_ROOT)
os.chdir(REPO_ROOT)

from kivy.clock import Clock  # noqa: E402

FAILURES = []


def check(name, fn):
    try:
        fn()
        print(f"  [PASS] {name}")
    except Exception as exc:  # noqa: BLE001 - report every failure, keep going
        FAILURES.append((name, exc))
        print(f"  [FAIL] {name}: {exc}")


def _running_mdapp():
    """Create a throwaway MDApp so KivyMD widgets can resolve `theme_cls`."""
    from kivymd.app import MDApp

    app = MDApp.get_running_app()
    if app is None:
        app = MDApp()
    return app


def _pump(seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        Clock.tick()
        time.sleep(0.01)
    Clock.tick()


def _new_sheet(height="320dp"):
    from kivymd.uix.bottomsheet import MDBottomSheet

    return MDBottomSheet(size_hint_y=None, height=height)


# --------------------------------------------------------------------------- #
# OI-062: sheet registry, orphan detection, sweep
# --------------------------------------------------------------------------- #
def test_present_sheet_registers_and_disposes():
    from kivy.core.window import Window

    import app_core.sheets as sheets

    _running_mdapp()
    app = SimpleNamespace(bottom_sheet=None)
    sheet = _new_sheet()
    sheets.present_sheet(app, sheet)
    assert app.bottom_sheet is sheet
    assert sheet in Window.children
    assert sheets.is_sheet_open(sheet) is True

    sheet.set_state("close")
    _pump(0.35)
    assert sheet not in Window.children, "closed sheet must leave the Window"
    assert app.bottom_sheet is None, "registry must be cleared on dispose"


def test_present_sheet_replaces_previous():
    from kivy.core.window import Window

    import app_core.sheets as sheets

    _running_mdapp()
    app = SimpleNamespace(bottom_sheet=None)
    first = _new_sheet()
    second = _new_sheet()
    sheets.present_sheet(app, first)
    sheets.present_sheet(app, second)
    assert app.bottom_sheet is second
    assert first not in Window.children, "replaced sheet must be removed"
    assert second in Window.children
    sheets.dispose_sheet(app, second, force=True)


def test_find_untracked_open_sheet():
    from kivy.core.window import Window

    import app_core.sheets as sheets

    _running_mdapp()
    app = SimpleNamespace(bottom_sheet=None, queue_sheet=None, lyrics_sheet=None)
    orphan = _new_sheet()
    Window.add_widget(orphan)
    orphan.set_state("open")  # added straight to the Window: the OI-062 bug
    try:
        found = sheets.find_untracked_open_sheet(app)
        assert found is orphan, "an unregistered open sheet must be discoverable"
        # A registered sheet is not an orphan.
        sheets.present_sheet(app, _new_sheet())
        assert sheets.find_untracked_open_sheet(app) is orphan
    finally:
        sheets.dispose_sheet(app, orphan, force=True)
        sheets.dispose_sheet(app, app.bottom_sheet, force=True)


def test_sweep_removes_closed_but_keeps_cached():
    from kivy.core.window import Window

    import app_core.sheets as sheets

    _running_mdapp()
    app = SimpleNamespace(bottom_sheet=None, queue_sheet=None, lyrics_sheet=None)
    stale = _new_sheet()
    Window.add_widget(stale)
    stale.set_state("close")  # closed but never removed
    cached = _new_sheet()
    cached._melodify_cached = True
    Window.add_widget(cached)
    cached.set_state("close")
    try:
        removed = sheets.sweep_sheets(app)
        assert removed >= 1, removed
        assert stale not in Window.children
        assert cached in Window.children, "the prewarmed queue sheet must survive"
    finally:
        sheets.dispose_sheet(app, cached, force=True)


def test_navigation_counts_closing_sheets():
    from app_core.navigation_coordinator import NavigationCoordinator

    _running_mdapp()
    closing = SimpleNamespace(state="close", status="closing_with_animation")
    assert NavigationCoordinator._sheet_is_open(closing) is True
    opened = SimpleNamespace(state="open", status="opened")
    assert NavigationCoordinator._sheet_is_open(opened) is True
    closed = SimpleNamespace(state="close", status="closed")
    assert NavigationCoordinator._sheet_is_open(closed) is False


def test_navigation_back_dismisses_orphan_sheet():
    from kivy.core.window import Window

    import app_core.sheets as sheets
    from app_core.navigation_coordinator import NavigationCoordinator

    _running_mdapp()
    app = SimpleNamespace(
        bottom_sheet=None,
        queue_sheet=None,
        lyrics_sheet=None,
        screen_history=[],
        root=None,
    )
    nav = NavigationCoordinator(app)
    orphan = _new_sheet()
    Window.add_widget(orphan)
    orphan.set_state("open")
    try:
        assert nav._close_open_overlays() is True, "Back must consume the orphan"
        assert orphan.state == "close"
    finally:
        sheets.dispose_sheet(app, orphan, force=True)


# --------------------------------------------------------------------------- #
# OI-061: per-screen bar policy + split bridge
# --------------------------------------------------------------------------- #
def _light_app():
    return SimpleNamespace(
        theme_cls=SimpleNamespace(
            theme_style="Light",
            backgroundColor=(0.98, 0.98, 0.98, 1.0),
            surfaceContainerColor=(0.95, 0.95, 0.95, 1.0),
        ),
        root=None,
    )


def test_resolve_screen_bars_policy():
    import services.android_system_ui as sui

    app = _light_app()
    status, nav, light_status, light_nav = sui.resolve_screen_bars(app, "home")
    assert status[:3] == (0.902, 0.902, 0.984), status  # #E6E6FB header top
    assert nav[:3] == (0.95, 0.95, 0.95), nav
    assert light_status is True and light_nav is True

    status, nav, light_status, light_nav = sui.resolve_screen_bars(app, "search")
    assert status[:3] == (0.98, 0.98, 0.98), status
    assert light_status is True and light_nav is True

    status, nav, light_status, light_nav = sui.resolve_screen_bars(app, "player")
    assert status[:3] == (0.071, 0.071, 0.09), status
    assert light_status is False and light_nav is False

    status, nav, light_status, light_nav = sui.resolve_screen_bars(app, "lyrics")
    assert light_status is False and light_nav is False

    app.theme_cls.theme_style = "Dark"
    status, nav, light_status, light_nav = sui.resolve_screen_bars(app, "home")
    assert status[:3] == (0.110, 0.106, 0.271), status  # #1C1B45 header top
    assert light_status is False and light_nav is False


def test_split_bridge_is_used_when_available():
    import services.android_system_ui as sui

    class SplitBridge:
        def __init__(self):
            self.split_calls = []
            self.legacy_calls = []

        def applyEdgeToEdgeSplit(self, activity, status_argb, nav_argb, light_status, light_nav):
            self.split_calls.append((status_argb, nav_argb, light_status, light_nav))

        def applyEdgeToEdge(self, activity, argb, light):
            self.legacy_calls.append((argb, light))

        def getSystemBarInsetsPx(self, activity):
            return [24, 48]

    service = sui.AndroidSystemUi()
    bridge = SplitBridge()
    service._bridge = bridge
    service._bridge_loaded = True
    service._activity = lambda: object()
    original = sui.platform
    sui.platform = "android"
    try:
        ok = service.apply((0.98, 0.98, 0.98, 1.0), (0.95, 0.95, 0.95, 1.0),
                           light_status=True, light_nav=False)
        assert ok is True
        assert len(bridge.split_calls) == 1, bridge.split_calls
        status_argb, nav_argb, light_status, light_nav = bridge.split_calls[0]
        assert status_argb != nav_argb, "bars must be tinted independently"
        assert (light_status, light_nav) == (True, False), "polarity must be independent"
        assert not bridge.legacy_calls
        # Identical re-apply is coalesced (no JNI churn on every frame).
        service.apply((0.98, 0.98, 0.98, 1.0), (0.95, 0.95, 0.95, 1.0),
                      light_status=True, light_nav=False)
        assert len(bridge.split_calls) == 1
    finally:
        sui.platform = original


def test_legacy_bridge_fallback():
    import services.android_system_ui as sui

    class LegacyBridge:
        def __init__(self):
            self.calls = []

        def applyEdgeToEdge(self, activity, argb, light):
            self.calls.append((argb, light))

        def getSystemBarInsetsPx(self, activity):
            return [24, 48]

    service = sui.AndroidSystemUi()
    bridge = LegacyBridge()
    service._bridge = bridge
    service._bridge_loaded = True
    service._activity = lambda: object()
    original = sui.platform
    sui.platform = "android"
    try:
        assert service.apply((0.2, 0.2, 0.2, 1.0), (0.9, 0.9, 0.9, 1.0),
                             light_status=False, light_nav=True) is True
        assert len(bridge.calls) == 1, bridge.calls
        assert bridge.calls[0][1] is False, "status-bar polarity wins on old APKs"
    finally:
        sui.platform = original


def test_nav_inset_clamp_is_display_scaled():
    """A stale nav-bar resource must not add a blank strip at the bottom.

    Exercises the clamp through `read_insets()` itself (rather than asserting a
    helper's range), so deleting the clamp branch fails this test.
    """
    import services.android_system_ui as sui

    class Bridge:
        def __init__(self, insets):
            self.insets = insets

        def getSystemBarInsetsPx(self, activity):
            return self.insets

    service = sui.AndroidSystemUi()
    service._bridge = Bridge([24, 4000])
    service._bridge_loaded = True
    service._activity = lambda: object()
    original = sui.platform
    sui.platform = "android"
    try:
        assert service.read_insets() == (24, 0), service.read_insets()
        service._bridge = Bridge([32, 48])
        assert service.read_insets() == (32, 48), service.read_insets()
        # The bound itself must scale with the display, not be a fixed 200 px.
        assert sui._max_nav_inset() >= 240, sui._max_nav_inset()
    finally:
        sui.platform = original


# --------------------------------------------------------------------------- #
# OI-059: persisted-theme fast read + startup ordering
# --------------------------------------------------------------------------- #
def test_early_theme_read():
    import app_core.early_startup as early

    tmpdir = tempfile.mkdtemp(prefix="melodify_early_")
    db_path = os.path.join(tmpdir, "music_app.db")
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO settings VALUES ('theme_style', 'Dark')")
    conn.commit()
    conn.close()

    previous = os.environ.get("MELODIFY_DB_PATH")
    os.environ["MELODIFY_DB_PATH"] = db_path
    try:
        assert early.fast_db_path() == os.path.abspath(db_path)
        assert early.read_persisted_theme() == "Dark"
        assert tuple(early.startup_clearcolor()[:3]) == (0.05, 0.05, 0.06)
    finally:
        if previous is None:
            os.environ.pop("MELODIFY_DB_PATH", None)
        else:
            os.environ["MELODIFY_DB_PATH"] = previous

    # Missing database -> light fallback, never an exception.
    os.environ["MELODIFY_DB_PATH"] = os.path.join(tmpdir, "absent.db")
    try:
        assert early.read_persisted_theme() == "Light"
    finally:
        if previous is None:
            os.environ.pop("MELODIFY_DB_PATH", None)
        else:
            os.environ["MELODIFY_DB_PATH"] = previous


def test_early_startup_never_imports_heavy_modules():
    """The fast path must not pull KivyMD / the DB worker before the bars."""
    import subprocess

    code = (
        "import os,sys;"
        "os.environ.setdefault('KIVY_HEADLESS','1');"
        "os.environ['MELODIFY_DB_PATH']=os.path.join(os.getcwd(),'__no_such_db__.db');"
        "sys.path.insert(0, '.');"
        "import kivy.utils as u;"
        "u.platform='android';"
        "import app_core.early_startup as e;"
        "e.read_persisted_theme();"
        "e.apply_startup_system_bars();"
        "bad=[m for m in ('kivymd','models.database','app_core.bootstrap','services.logger') "
        "if m in sys.modules];"
        "print('BAD='+','.join(bad))"
    )
    out = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert out.returncode == 0, out.stderr[-800:]
    assert "BAD=\n" in out.stdout + "\n", out.stdout[-400:]


def test_nav_shell_not_gated_on_home_loading():
    with open(os.path.join(REPO_ROOT, "views", "main.kv"), encoding="utf-8") as fh:
        kv = fh.read()
    block = kv.split("id: bottom_nav", 1)[1][:1200]
    bindings = [line for line in block.splitlines() if line.strip().startswith(("opacity:", "height:", "disabled:"))]
    assert bindings, block[:300]
    for line in bindings:
        assert "app.splash_completed" in line, line
        assert "home_loading" not in line, f"nav must not wait behind the Home shimmer: {line}"


def test_library_refresh_out_of_prewarm_chain():
    from app_core.bootstrap import AppBootstrap

    calls = {"refresh": 0, "built": []}

    class SM:
        def has_screen(self, name):
            return name in calls["built"]

        def get_screen(self, name):
            calls["built"].append(name)
            return SimpleNamespace(name=name)

    app = SimpleNamespace(
        transition_in_progress=False,
        playback_ui=None,
        refresh_library_data=lambda: calls.__setitem__("refresh", calls["refresh"] + 1),
    )
    bootstrap = AppBootstrap(app)
    bootstrap.deferred_screen_prewarm(SM(), names=["library"], interval=0.0)
    _pump(0.1)
    assert calls["built"] == ["library"], calls
    assert calls["refresh"] == 0, "library data must not be refreshed in the prewarm chain"


def test_prewarm_yields_during_transition():
    from app_core.bootstrap import AppBootstrap

    built = []

    class SM:
        def has_screen(self, name):
            return name in built

        def get_screen(self, name):
            built.append(name)

    class Ids(dict):
        def __getattr__(self, name):
            try:
                return self[name]
            except KeyError as exc:
                raise AttributeError(name) from exc

    app = SimpleNamespace(transition_in_progress=True)
    bootstrap = AppBootstrap(app)
    bootstrap._prewarm_queue = ["player"]
    app.root = SimpleNamespace(ids=Ids(screen_manager=SM()))
    bootstrap.prewarm_next_screen()
    assert built == [], "must not build screens while a transition is animating"
    app.transition_in_progress = False
    _pump(0.35)
    assert built == ["player"], built


# --------------------------------------------------------------------------- #
# OI-060: search pill geometry
# --------------------------------------------------------------------------- #
def test_search_pill_field_spans_card():
    with open(os.path.join(REPO_ROOT, "views", "screens", "search.kv"), encoding="utf-8") as fh:
        kv = fh.read()
    field_block = kv.split("id: search_input", 1)[1][:1600]
    assert 'size_hint: 1, 1' in field_block, "the field must fill the pill card"
    assert "radius: dp(28)" in field_block
    # Keep KivyMD's filled+leading-icon envelope; only the trailing side is
    # widened for the overlaid clear button (OI-060).
    assert "dp(52)" in field_block, "the leading icon would overlap the text"
    assert "dp(56)" in field_block, "the clear button needs its trailing band"
    assert "len(self._lines)" in field_block, "text must stay vertically centred"
    # The old asymmetric inner box (12dp left / 8dp right + a sibling button).
    assert 'padding: ["12dp", "0dp", "8dp", "0dp"]' not in kv
    assert "MDRelativeLayout" in kv.split("id: search_bar_card", 1)[1][:700], "clear button must overlay"
    clear_block = kv.split("id: search_clear_btn", 1)[1][:400]
    assert '"right": .97' in clear_block, clear_block[:200]


def test_searchscreen_layout_geometry_search_pill():
    """Verify SearchScreen layout: search_input, leading icon, hint text, clear_btn
    all lie inside search_bar_card's bounding box with symmetrical padding.
    
    This is a headless widget tree geometry test using KIVY_HEADLESS=1.
    """
    from kivy.lang import Builder
    from kivy.core.window import Window
    from kivymd.app import MDApp
    
    # Load the search.kv
    kv_path = os.path.join(REPO_ROOT, "views", "screens", "search.kv")
    Builder.load_file(kv_path)
    
    # Create a minimal app
    class TestApp(MDApp):
        search_placeholder = "Search..."
        active_search_provider = "all"
        show_ai_songs = False
        
        def font_for_text(self, text):
            return "Roboto"
        
        def perform_search(self, text):
            pass
        
        def on_search_text_change(self, text):
            pass
        
        def on_search_focus_change(self, focus):
            pass
        
        def clear_search_input(self):
            pass
        
        def show_search_filter_dialog(self):
            pass
    
    app = TestApp()
    app.run_prepare()
    
    try:
        # Create the SearchScreen
        from views.screens import SearchScreen
        screen = SearchScreen(name="search")
        screen.app = app
        
        # Add to window and trigger layout
        Window.add_widget(screen)
        app.root = screen
        
        # Pump clock to process layout
        for _ in range(10):
            from kivy.clock import Clock
            Clock.tick()
        
        # Find the search_bar_card
        search_bar_card = screen.ids.get("search_bar_card")
        search_input = screen.ids.get("search_input")
        search_clear_btn = screen.ids.get("search_clear_btn")
        
        assert search_bar_card is not None, "search_bar_card not found"
        assert search_input is not None, "search_input not found"
        assert search_clear_btn is not None, "search_clear_btn not found"
        
        # Get bounding boxes in window coordinates
        card_x, card_y = search_bar_card.to_window(*search_bar_card.pos)
        card_w, card_h = search_bar_card.size
        card_left = card_x
        card_right = card_x + card_w
        card_top = card_y + card_h
        card_bottom = card_y
        
        # Check search_input is inside card
        input_x, input_y = search_input.to_window(*search_input.pos)
        input_w, input_h = search_input.size
        input_left = input_x
        input_right = input_x + input_w
        input_top = input_y + input_h
        input_bottom = input_y
        
        # search_input should be within card bounds (with small tolerance for rounding)
        tol = 2  # pixels
        assert input_left >= card_left - tol, f"search_input left ({input_left}) outside card left ({card_left})"
        assert input_right <= card_right + tol, f"search_input right ({input_right}) outside card right ({card_right})"
        assert input_top <= card_top + tol, f"search_input top ({input_top}) outside card top ({card_top})"
        assert input_bottom >= card_bottom - tol, f"search_input bottom ({input_bottom}) outside card bottom ({card_bottom})"
        
        # Check MDTextFieldLeadingIcon is inside card (via search_input's children)
        leading_icon = None
        for child in search_input.children:
            if child.__class__.__name__ == "MDTextFieldLeadingIcon":
                leading_icon = child
                break
        assert leading_icon is not None, "MDTextFieldLeadingIcon not found in search_input children"
        
        icon_x, icon_y = leading_icon.to_window(*leading_icon.pos)
        icon_w, icon_h = leading_icon.size
        icon_left = icon_x
        icon_right = icon_x + icon_w
        icon_top = icon_y + icon_h
        icon_bottom = icon_y
        
        assert icon_left >= card_left - tol, f"leading_icon left ({icon_left}) outside card left ({card_left})"
        assert icon_right <= card_right + tol, f"leading_icon right ({icon_right}) outside card right ({card_right})"
        assert icon_top <= card_top + tol, f"leading_icon top ({icon_top}) outside card top ({card_top})"
        assert icon_bottom >= card_bottom - tol, f"leading_icon bottom ({icon_bottom}) outside card bottom ({card_bottom})"
        
        # Check MDTextFieldHintText is inside card (via search_input's children)
        hint_text = None
        for child in search_input.children:
            if child.__class__.__name__ == "MDTextFieldHintText":
                hint_text = child
                break
        assert hint_text is not None, "MDTextFieldHintText not found in search_input children"
        
        hint_x, hint_y = hint_text.to_window(*hint_text.pos)
        hint_w, hint_h = hint_text.size
        hint_left = hint_x
        hint_right = hint_x + hint_w
        hint_top = hint_y + hint_h
        hint_bottom = hint_y
        
        assert hint_left >= card_left - tol, f"hint_text left ({hint_left}) outside card left ({card_left})"
        assert hint_right <= card_right + tol, f"hint_text right ({hint_right}) outside card right ({card_right})"
        assert hint_top <= card_top + tol, f"hint_text top ({hint_top}) outside card top ({card_top})"
        assert hint_bottom >= card_bottom - tol, f"hint_text bottom ({hint_bottom}) outside card bottom ({card_bottom})"
        
        # Check search_clear_btn is inside card
        clear_x, clear_y = search_clear_btn.to_window(*search_clear_btn.pos)
        clear_w, clear_h = search_clear_btn.size
        clear_left = clear_x
        clear_right = clear_x + clear_w
        clear_top = clear_y + clear_h
        clear_bottom = clear_y
        
        assert clear_left >= card_left - tol, f"clear_btn left ({clear_left}) outside card left ({card_left})"
        assert clear_right <= card_right + tol, f"clear_btn right ({clear_right}) outside card right ({card_right})"
        assert clear_top <= card_top + tol, f"clear_btn top ({clear_top}) outside card top ({card_top})"
        assert clear_bottom >= card_bottom - tol, f"clear_btn bottom ({clear_bottom}) outside card bottom ({card_bottom})"
        
        # Verify symmetrical padding: left and right padding from card edges should be similar
        left_padding = input_left - card_left
        right_padding = card_right - input_right
        padding_diff = abs(left_padding - right_padding)
        assert padding_diff <= 4, f"Asymmetrical padding: left={left_padding}, right={right_padding}, diff={padding_diff} > 4px"
        
        # Verify search_input fills card vertically (centered)
        vertical_center_card = card_y + card_h / 2
        vertical_center_input = input_y + input_h / 2
        vertical_diff = abs(vertical_center_card - vertical_center_input)
        assert vertical_diff <= 2, f"search_input not vertically centered in card: diff={vertical_diff}px"
        
        print("  [PASS] SearchScreen layout geometry: all elements inside search_bar_card with symmetrical padding")
        
    finally:
        Window.remove_widget(screen)
        app.stop()
        app.run_cleanup()


# --------------------------------------------------------------------------- #
# OI-063: pause/resume recovery
# --------------------------------------------------------------------------- #
def test_pause_keeps_theme_and_flushes_off_thread():
    import kivy.utils as kivy_utils
    from kivy.core.window import Window

    import app_core.lifecycle as lifecycle_mod
    from app_core.lifecycle import ApplicationLifecycle

    theme_bg = (0.98, 0.98, 0.98, 1.0)
    app = SimpleNamespace(
        theme_cls=SimpleNamespace(backgroundColor=theme_bg),
        player_controller=None,
    )
    lc = ApplicationLifecycle(app)

    flushes = []
    original_flush = lifecycle_mod.flush_db_writes
    original_platform = kivy_utils.platform

    def fake_flush(timeout=0.0):
        flushes.append((threading.current_thread().name, timeout))

    lifecycle_mod.flush_db_writes = fake_flush
    try:
        # `on_pause` only touches the clearcolor on Android, so run the real
        # branch instead of calling the helper ourselves - a helper call would
        # mask a revert to `Window.clearcolor = [0, 0, 0, 1]`.
        kivy_utils.platform = "android"
        Window.clearcolor = [0, 0, 0, 1]
        assert lc.on_pause() is True, "on_pause must keep audio/process alive"
    finally:
        kivy_utils.platform = original_platform
        lifecycle_mod.flush_db_writes = original_flush

    assert list(Window.clearcolor)[:3] == [0.98, 0.98, 0.98], Window.clearcolor
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and not flushes:
        time.sleep(0.02)
    assert flushes, "DB flush must still happen"
    main_name = threading.main_thread().name
    assert any(name != main_name for name, _ in flushes), (
        "the bulk flush must still leave the Kivy thread"
    )
    assert flushes[0][1] <= 0.5, (
        f"the inline drain must be bounded, not the old 1.5 s stall: {flushes[0]}"
    )


def test_resume_schedules_repaint():
    import app_core.lifecycle as lifecycle_mod
    from app_core.lifecycle import ApplicationLifecycle

    app = SimpleNamespace(
        theme_cls=SimpleNamespace(backgroundColor=(0.05, 0.05, 0.06, 1.0)),
        player_controller=None,
    )
    lc = ApplicationLifecycle(app)
    repaints = []
    lc._repaint_after_resume = lambda dt=None: repaints.append(dt)
    lc.on_resume()
    _pump(0.05)
    assert repaints, "resume must schedule a repaint"


def test_repaint_recycles_gl_assets():
    """Resume must actually recycle GL assets, refresh bars and request a frame.

    The old body only proved "does not raise", so emptying
    `_repaint_after_resume` still passed.
    """
    from kivy.core.window import Window

    import services.android_system_ui as sui
    import views.components as components
    from app_core.lifecycle import ApplicationLifecycle

    calls = {"recycle": 0, "bars": [], "header": 0, "player": 0, "update": 0}

    class StubApp:
        theme_cls = SimpleNamespace(backgroundColor=(0.98, 0.98, 0.98, 1.0))

        def _refresh_home_header_texture(self):
            calls["header"] += 1

        def _refresh_player_background_texture(self):
            calls["player"] += 1

    def fake_recycle(root=None):
        calls["recycle"] += 1
        return 3

    def fake_bars(app, force=False, screen_name=None):
        calls["bars"].append(bool(force))

    original_recycle = components.recycle_gl_assets
    original_bars = sui.refresh_system_bars
    original_ask = getattr(Window.canvas, "ask_update", None)
    patched_update = False
    components.recycle_gl_assets = fake_recycle
    sui.refresh_system_bars = fake_bars
    try:
        def fake_ask(*args, **kwargs):
            calls["update"] += 1

        try:
            Window.canvas.ask_update = fake_ask
            patched_update = True
        except Exception:
            patched_update = False
        ApplicationLifecycle(StubApp())._repaint_after_resume()
    finally:
        components.recycle_gl_assets = original_recycle
        sui.refresh_system_bars = original_bars
        if patched_update:
            try:
                Window.canvas.ask_update = original_ask
            except Exception:
                pass

    assert calls["recycle"] == 1, calls
    assert calls["bars"] == [True], f"bars must be re-applied with force=True: {calls}"
    assert calls["header"] == 1 and calls["player"] == 1, calls
    if patched_update:
        assert calls["update"] == 1, f"resume must ask for a frame: {calls}"


def test_recycle_gl_assets_rebuilds_shimmer_texture():
    """`recycle_gl_assets` must drop the EGL-bound shimmer band (OI-063)."""
    from kivy.core.window import Window

    from views.components import ShimmerLoading, recycle_gl_assets

    _running_mdapp()
    shimmer = ShimmerLoading(size=(120, 16))
    Window.add_widget(shimmer)
    sentinel = object()
    try:
        ShimmerLoading._SHIMMER_TEX_CACHE["band"] = sentinel
        shimmer._shimmer_tex = sentinel
        recycled = recycle_gl_assets()
        assert recycled >= 1, recycled
        assert ShimmerLoading._SHIMMER_TEX_CACHE.get("band") is not sentinel, (
            "a texture uploaded in the dead EGL context must not be reused"
        )
        assert shimmer._shimmer_tex is not sentinel, "the widget must be rebuilt"
        assert tuple(shimmer._shimmer_tex.size) == (64, 1), shimmer._shimmer_tex.size
    finally:
        Window.remove_widget(shimmer)


def test_theme_clearcolor_never_black():
    from app_core.lifecycle import ApplicationLifecycle

    app = SimpleNamespace(theme_cls=SimpleNamespace(backgroundColor=(0.07, 0.07, 0.09, 1.0)))
    lc = ApplicationLifecycle(app)
    color = lc._theme_clearcolor()
    assert list(color)[:3] == [0.07, 0.07, 0.09], color

    bare = SimpleNamespace(theme_cls=None)
    fallback = ApplicationLifecycle(bare)._theme_clearcolor()
    assert list(fallback)[:3] != [0, 0, 0], fallback


def test_sheet_call_sites_route_through_registry():
    """Every sheet must be registered on the app, not dropped straight on `Window`.

    `present_sheet` itself is covered above; this is the regression guard for the
    actual OI-062 bug - a call site that reverts to `Window.add_widget(sheet)`
    would keep the modal above the next screen, swallowing every tap.
    """
    for rel, expected_calls in (
        ("app_core/playlist_options_coordinator.py", 5),
        ("app_core/catalog_coordinator.py", 1),
    ):
        with open(os.path.join(REPO_ROOT, rel), encoding="utf-8") as fh:
            src = fh.read()
        assert "from app_core.sheets import" in src, rel
        assert src.count("present_sheet(") == expected_calls, (
            rel,
            src.count("present_sheet("),
        )
        assert "Window.add_widget" not in src, f"{rel} must not add a sheet directly"

    with open(
        os.path.join(REPO_ROOT, "app_core", "playback_ui_coordinator.py"), encoding="utf-8"
    ) as fh:
        queue_src = fh.read()
    assert queue_src.count("Window.add_widget") == 1, (
        "only the prewarmed Up Next sheet may be added directly: "
        f"{queue_src.count('Window.add_widget')} site(s)"
    )
    tail = queue_src.split("Window.add_widget", 1)[1][:300]
    assert "_melodify_cached = True" in tail, (
        "the directly-added queue sheet must be marked cached so the sweep keeps "
        "its prewarmed rows"
    )


def test_main_applies_startup_shell_before_kivy():
    """`main.py` must paint the window before the rest of the import stack."""
    with open(os.path.join(REPO_ROOT, "main.py"), encoding="utf-8") as fh:
        src = fh.read()
    anchor = src.index("from kivy.loader import Loader")
    early = src[:anchor]
    assert 'if platform == "android":' in early, "early shell must be Android-gated"
    assert "apply_startup_system_bars()" in early, "bars must be applied before Kivy"
    assert "apply_startup_clearcolor()" in early, "clearcolor must be themed before Kivy"
    assert early.index("apply_startup_system_bars()") < early.index(
        "apply_startup_clearcolor()"
    ), "paint the decor background before the clearcolor"


def test_early_startup_android_branch_uses_persisted_theme():
    """The Android branch must force-apply the *persisted* theme's Home colours."""
    import kivy.utils as kivy_utils

    import app_core.early_startup as early
    import services.android_system_ui as sui

    def run_with_theme(theme: str):
        tmpdir = tempfile.mkdtemp(prefix="melodify_early_android_")
        db_path = os.path.join(tmpdir, "music_app.db")
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO settings VALUES ('theme_style', ?)", (theme,))
        conn.commit()
        conn.close()

        applied = []

        class FakeUi:
            def apply(self, status, nav, light_status=None, light_nav=None,
                      force=False, light_icons=None):
                applied.append((status, nav, light_status, light_nav, force))
                return True

        previous_db = os.environ.get("MELODIFY_DB_PATH")
        original_platform = kivy_utils.platform
        original_get = sui.get_android_system_ui
        os.environ["MELODIFY_DB_PATH"] = db_path
        sui.get_android_system_ui = lambda: FakeUi()
        kivy_utils.platform = "android"
        try:
            assert early.apply_startup_system_bars() is True
        finally:
            kivy_utils.platform = original_platform
            sui.get_android_system_ui = original_get
            if previous_db is None:
                os.environ.pop("MELODIFY_DB_PATH", None)
            else:
                os.environ["MELODIFY_DB_PATH"] = previous_db
        assert len(applied) == 1, applied
        return applied[0]

    status, nav, light_status, light_nav, force = run_with_theme("Light")
    assert force is True, "startup must bypass the coalescing cache"
    assert tuple(status) == tuple(sui._HOME_STATUS_LIGHT), status
    assert nav[:3] == (0.95, 0.95, 0.95), nav
    assert (light_status, light_nav) == (True, True), (light_status, light_nav)

    # Dark is the case that regressed: `resolve_screen_bars()` reads
    # `app.theme_cls`, so a bare hint object silently resolved as Light.
    status, nav, light_status, light_nav, force = run_with_theme("Dark")
    assert tuple(status) == tuple(sui._HOME_STATUS_DARK), status
    assert nav[:3] == (0.11, 0.11, 0.13), nav
    assert (light_status, light_nav) == (False, False), (light_status, light_nav)


def test_java_bridge_exposes_split_entry_point():
    """The Java side must actually contain the split entry point (OI-061)."""
    path = os.path.join(
        REPO_ROOT, "android_src", "org", "shivam", "music", "SystemUiBridge.java"
    )
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    assert "public static void applyEdgeToEdgeSplit(" in src, (
        "the Python probe would silently fall back to the coupled 3-arg bridge"
    )
    assert "public static void applyEdgeToEdge(" in src, "legacy entry point must stay"
    assert "private static void applyInternal(" in src
    # android.api is 33 (buildozer.spec:58), so every newer API must be guarded.
    assert "Build.VERSION.SDK_INT >= 30" in src
    assert "Build.VERSION.SDK_INT >= 29" in src
    assert "setStatusBarColor(transparentBars ? Color.TRANSPARENT : statusArgb)" in src
    assert "setNavigationBarColor(transparentBars ? Color.TRANSPARENT : navArgb)" in src


def test_cached_queue_sheet_survives_close():
    """The prewarmed Up Next drawer must not be disposed by its own close.

    It is added straight to the Window and marked `_melodify_cached`; removing it
    on close left `app._queue_render_key` matching, so reopening showed an empty
    drawer (close -> reopen -> no rows).
    """
    from kivy.core.window import Window

    import app_core.sheets as sheets

    _running_mdapp()
    app = SimpleNamespace(bottom_sheet=None, queue_sheet=None, lyrics_sheet=None)
    sheet = _new_sheet()
    sheet._melodify_cached = True
    Window.add_widget(sheet)
    app.queue_sheet = sheet
    try:
        sheet.set_state("close")
        _pump(0.1)
        assert sheets.dispose_sheet(app, sheet, "queue_sheet") is False
        assert sheet in Window.children

        # The scheduled force-dispose backup must respect the cache too.
        sheets.close_sheet(app, sheet, "queue_sheet")
        _pump(1.3)
        assert sheet in Window.children, "the cached queue drawer must survive its own close"
        assert app.queue_sheet is sheet
        assert sheets.is_sheet_closed(sheet) is True

        # An explicit forced dispose (replacement/orphan cleanup) still removes it.
        assert sheets.dispose_sheet(app, sheet, "queue_sheet", force=True) is True
        assert sheet not in Window.children
        assert app.queue_sheet is None
    finally:
        sheets.dispose_sheet(app, sheet, "queue_sheet", force=True)


def test_close_sheet_is_idempotent():
    """Back + X on the same sheet must request one close, not two."""
    import app_core.sheets as sheets

    _running_mdapp()
    app = SimpleNamespace(bottom_sheet=None, queue_sheet=None, lyrics_sheet=None)
    sheet = _new_sheet()
    calls = []
    original = sheet.set_state

    def counting(state, *args, **kwargs):
        calls.append(state)
        return original(state, *args, **kwargs)

    sheet.set_state = counting
    try:
        assert sheets.close_sheet(app, sheet) is True
        assert sheets.close_sheet(app, sheet) is False, "second close must be a no-op"
        assert calls.count("close") == 1, calls
    finally:
        sheets.dispose_sheet(app, sheet, "bottom_sheet", force=True)


def main() -> int:
    print("[TEST] OI-059..OI-063 Wave 1 regressions")
    check("OI-062 sheet registry present/dispose", test_present_sheet_registers_and_disposes)
    check("OI-062 present replaces previous", test_present_sheet_replaces_previous)
    check("OI-062 orphan sheet detection", test_find_untracked_open_sheet)
    check("OI-062 sweep keeps cached queue sheet", test_sweep_removes_closed_but_keeps_cached)
    check("OI-062 closing states count as open", test_navigation_counts_closing_sheets)
    check("OI-062 Back dismisses orphan sheet", test_navigation_back_dismisses_orphan_sheet)
    check("OI-062 call sites use the registry", test_sheet_call_sites_route_through_registry)
    check("OI-062 cached queue sheet survives close", test_cached_queue_sheet_survives_close)
    check("OI-062 close is idempotent", test_close_sheet_is_idempotent)
    check("OI-061 per-screen bar policy", test_resolve_screen_bars_policy)
    check("OI-061 split bridge call", test_split_bridge_is_used_when_available)
    check("OI-061 legacy bridge fallback", test_legacy_bridge_fallback)
    check("OI-061 nav inset clamp bound", test_nav_inset_clamp_is_display_scaled)
    check("OI-061 Java split entry point", test_java_bridge_exposes_split_entry_point)
    check("OI-059 persisted theme fast read", test_early_theme_read)
    check("OI-059 no heavy imports on fast path", test_early_startup_never_imports_heavy_modules)
    check("OI-059 nav shell not gated on home_loading", test_nav_shell_not_gated_on_home_loading)
    check("OI-059 library refresh out of prewarm", test_library_refresh_out_of_prewarm_chain)
    check("OI-059 prewarm yields during transition", test_prewarm_yields_during_transition)
    check("OI-059 main.py paints before Kivy", test_main_applies_startup_shell_before_kivy)
    check("OI-059 Android branch uses saved theme", test_early_startup_android_branch_uses_persisted_theme)
    check("OI-060 search pill spans card", test_search_pill_field_spans_card)
    check("OI-063 pause keeps theme, flush off-thread", test_pause_keeps_theme_and_flushes_off_thread)
    check("OI-063 resume schedules repaint", test_resume_schedules_repaint)
    check("OI-063 repaint recycles GL assets", test_repaint_recycles_gl_assets)
    check("OI-063 recycle rebuilds shimmer texture", test_recycle_gl_assets_rebuilds_shimmer_texture)
    check("OI-063 clearcolor never black", test_theme_clearcolor_never_black)

    if FAILURES:
        print(f"\n[FAILED] {len(FAILURES)} check(s) failed")
        for name, exc in FAILURES:
            print(f"  - {name}: {exc}")
        return 1
    print(f"\n[ALL PASSED] 27/27 OI-059..OI-063 Wave 1 checks succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
