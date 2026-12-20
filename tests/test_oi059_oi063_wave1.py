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

_TEST_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# Under mutmut the tests are copied to <repo>/mutants/tests and generated
# source trampolines live in <repo>/mutants; structural/source-inspection
# assertions must read the authoritative checkout one level up (the mutants
# copy of playback_ui_coordinator.py, for example, contains 86 generated
# `Window.add_widget` strings). Keep _TEST_ROOT on sys.path so imports still
# resolve to the mutated modules.
REPO_ROOT = (
    os.path.abspath(os.path.join(_TEST_ROOT, os.pardir))
    if os.path.basename(_TEST_ROOT) == "mutants"
    else _TEST_ROOT
)
sys.path.insert(0, _TEST_ROOT)
os.chdir(_TEST_ROOT)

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
def _bar_app(theme_style="Light", bg=(0.98, 0.98, 0.98, 1.0),
             surface=(0.95, 0.95, 0.95, 1.0), root_bg=None):
    return SimpleNamespace(
        theme_cls=SimpleNamespace(
            theme_style=theme_style,
            backgroundColor=bg,
            surfaceContainerColor=surface,
        ),
        root=SimpleNamespace(md_bg_color=root_bg) if root_bg is not None else None,
    )


def test_resolve_screen_bars_policy():
    """DEC-052/OI-056: colors and polarity derive from the rendered edges,
    not from hardcoded per-screen allowlists."""
    import services.android_system_ui as sui

    light_app = _bar_app()
    for screen in ("home", "search", "player", "lyrics"):
        status, nav, light_status, light_nav = sui.resolve_screen_bars(light_app, screen)
        assert status[:3] == (0.98, 0.98, 0.98), (screen, status)
        assert nav[:3] == (0.95, 0.95, 0.95), (screen, nav)
        assert (light_status, light_nav) == (True, True), (screen, light_status, light_nav)

    # OI-056: Player/Lyrics paint the root dark even in the Light theme, so
    # status icons must be light while the bottom nav surface stays light.
    dark_backdrop = _bar_app(root_bg=(0.07, 0.07, 0.09, 1.0))
    for screen in ("player", "lyrics"):
        status, nav, light_status, light_nav = sui.resolve_screen_bars(dark_backdrop, screen)
        assert status[:3] == (0.07, 0.07, 0.09), (screen, status)
        assert nav[:3] == (0.95, 0.95, 0.95), (screen, nav)
        assert (light_status, light_nav) == (False, True), (
            screen, light_status, light_nav
        )

    # A screen switch repaints the root; polarity follows it with no allowlist.
    dark_backdrop.root.md_bg_color = (0.98, 0.98, 0.98, 1.0)
    status, nav, light_status, light_nav = sui.resolve_screen_bars(dark_backdrop, "player")
    assert (status[:3], light_status, light_nav) == ((0.98, 0.98, 0.98), True, True)

    dark_app = _bar_app(
        "Dark", bg=(0.05, 0.05, 0.06, 1.0),
        surface=(0.11, 0.11, 0.13, 1.0), root_bg=(0.05, 0.05, 0.06, 1.0),
    )
    for screen in ("home", "search", "player", "lyrics"):
        status, nav, light_status, light_nav = sui.resolve_screen_bars(dark_app, screen)
        assert status[:3] == (0.05, 0.05, 0.06), (screen, status)
        assert nav[:3] == (0.11, 0.11, 0.13), (screen, nav)
        assert (light_status, light_nav) == (False, False), (screen, light_status, light_nav)

    # Before the KV tree exists (early startup / headless) the theme is the
    # fallback, with polarity derived from those colors.
    no_root = _bar_app("Dark", bg=(0.05, 0.05, 0.06, 1.0),
                       surface=(0.11, 0.11, 0.13, 1.0))
    status, nav, light_status, light_nav = sui.resolve_screen_bars(no_root, "home")
    assert status[:3] == (0.05, 0.05, 0.06), status
    assert nav[:3] == (0.11, 0.11, 0.13), nav
    assert (light_status, light_nav) == (False, False), (light_status, light_nav)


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
        assert service.read_insets() == (24, 0, 0, 0, 0), service.read_insets()
        service._bridge = Bridge([32, 48])
        assert service.read_insets() == (32, 48, 0, 0, 0), service.read_insets()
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
    from kivy.app import App
    from kivy.clock import Clock
    from kivy.core.window import Window
    from kivy.lang import Builder
    from kivy.lang.builder import global_idmap
    from kivy.properties import BooleanProperty, StringProperty
    from kivymd.app import MDApp
    import views.components  # noqa: F401  # registers HiddenCollapseIconButton

    class TestApp(MDApp):
        search_placeholder = StringProperty("Search...")
        active_search_provider = StringProperty("all")
        show_ai_songs = BooleanProperty(False)
        search_state = StringProperty("empty")
        search_loading = BooleanProperty(False)
        search_history_visible = BooleanProperty(False)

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

        def clear_search_history(self):
            pass

        def show_search_filter_dialog(self):
            pass

    prev_app = MDApp.get_running_app()
    prev_idmap_app = global_idmap.get("app")
    app = TestApp()
    MDApp._running_app = app
    App._running_app = app
    global_idmap["app"] = app
    kv_path = os.path.join(REPO_ROOT, "views", "screens", "search.kv")
    Builder.unload_file(kv_path)
    Builder.load_file(kv_path)
    screen = None
    try:
        from views.screens import SearchScreen

        screen = SearchScreen(name="search")
        screen.app = app
        app.root = screen
        Window.add_widget(screen)
        screen.size = Window.size
        for _ in range(10):
            Clock.tick()
            screen.do_layout()

        search_bar_card = screen.ids.get("search_bar_card")
        search_input = screen.ids.get("search_input")
        search_clear_btn = screen.ids.get("search_clear_btn")

        assert search_bar_card is not None, "search_bar_card not found"
        assert search_input is not None, "search_input not found"
        assert search_clear_btn is not None, "search_clear_btn not found"

        card_x, card_y = search_bar_card.to_window(*search_bar_card.pos)
        card_w, card_h = search_bar_card.size
        card_left = card_x
        card_right = card_x + card_w
        card_top = card_y + card_h
        card_bottom = card_y
        
        # Inside MDRelativeLayout, call to_window on the child so MDRelativeLayout applies initial=False to_parent
        input_x, input_y = search_input.to_window(*search_input.pos)
        input_w, input_h = search_input.size
        input_left = input_x
        input_right = input_x + input_w
        input_top = input_y + input_h
        input_bottom = input_y

        tol = 2  # pixels
        assert input_left >= card_left - tol, f"search_input left ({input_left}) outside card left ({card_left})"
        assert input_right <= card_right + tol, f"search_input right ({input_right}) outside card right ({card_right})"
        assert input_top <= card_top + tol, f"search_input top ({input_top}) outside card top ({card_top})"
        assert input_bottom >= card_bottom - tol, f"search_input bottom ({input_bottom}) outside card bottom ({card_bottom})"
        assert abs(input_y - card_bottom) <= tol, f"search_input dropped off card: input_y={input_y}, card_y={card_bottom}"

        # MDTextFieldLeadingIcon and MDTextFieldHintText are metadata children whose canvas draws
        # relative to search_input; ensure both are attached to search_input inside card.
        leading_icon = next(
            (c for c in search_input.children if c.__class__.__name__ == "MDTextFieldLeadingIcon"),
            None,
        )
        assert leading_icon is not None, "MDTextFieldLeadingIcon not found in search_input children"
        icon_x, icon_y = leading_icon.parent.to_window(*leading_icon.pos)
        assert card_left - tol <= icon_x <= card_right + tol
        assert card_bottom - tol <= icon_y <= card_top + tol

        hint_text = next(
            (c for c in search_input.children if c.__class__.__name__ == "MDTextFieldHintText"),
            None,
        )
        assert hint_text is not None, "MDTextFieldHintText not found in search_input children"
        hint_x, hint_y = hint_text.parent.to_window(*hint_text.pos)
        assert card_left - tol <= hint_x <= card_right + tol
        assert card_bottom - tol <= hint_y <= card_top + tol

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
        if screen is not None:
            Window.remove_widget(screen)
        MDApp._running_app = prev_app
        App._running_app = prev_app
        if prev_idmap_app is not None:
            global_idmap["app"] = prev_idmap_app
        elif "app" in global_idmap:
            del global_idmap["app"]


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
    assert tuple(status) == tuple(early._LIGHT_BG), status
    assert nav[:3] == (0.95, 0.95, 0.95), nav
    assert (light_status, light_nav) == (True, True), (light_status, light_nav)

    # Dark is the case that regressed: `resolve_screen_bars()` reads
    # `app.theme_cls`, so a bare hint object silently resolved as Light.
    status, nav, light_status, light_nav, force = run_with_theme("Dark")
    assert tuple(status) == tuple(early._DARK_BG), status
    assert nav[:3] == (0.11, 0.11, 0.13), nav
    assert (light_status, light_nav) == (False, False), (light_status, light_nav)


def test_java_bridge_exposes_split_entry_point():
    """The Java side must actually contain the split entry point (OI-061)."""
    path = os.path.join(
        REPO_ROOT, "android_src", "org", "shivam", "music", "SystemUiBridge.java"
    )
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    assert "public static void applyEdgeToEdgeSplit(final Activity activity" in src, (
        "the Python probe would silently fall back to the coupled 3-arg bridge"
    )
    assert "public static void applyEdgeToEdge(final Activity activity" in src, "legacy entry point must stay"
    assert "private static void applyInternal(final Activity activity" in src
    # android.api is 33 (buildozer.spec:58), so every newer API must be guarded.
    assert "Build.VERSION.SDK_INT >= 30" in src
    assert "Build.VERSION.SDK_INT >= 29" in src
    # DEC-052: bars are always transparent; icon polarity comes from the
    # WindowInsetsController appearance mask only.
    assert "window.setStatusBarColor(Color.TRANSPARENT);" in src
    assert "window.setNavigationBarColor(Color.TRANSPARENT);" in src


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



def test_is_widget_effectively_visible():
    """Test _is_widget_effectively_visible handles tree visibility & ScreenManager."""
    import views.components as components
    from kivy.uix.screenmanager import ScreenManager, Screen
    from kivy.uix.widget import Widget

    class SelfParent(Widget):
        @property
        def parent(self):
            return self

    root = Widget(size=(360, 640))
    parent = Widget(size=(300, 200), pos=(30, 100))
    child = Widget(size=(100, 50), pos=(10, 10))
    hidden_child = Widget(size=(100, 50), pos=(10, 10), opacity=0)
    root.add_widget(parent)
    parent.add_widget(child)
    parent.add_widget(hidden_child)

    assert components._is_widget_effectively_visible(child) is True
    assert components._is_widget_effectively_visible(hidden_child) is False
    assert components._is_widget_effectively_visible(Widget(size=(100, 50))) is False
    assert components._is_widget_effectively_visible(Widget(size=(0, 50))) is False

    sp = SelfParent(size=(360, 640))
    leaf = Widget(size=(100, 50))
    sp.add_widget(leaf)
    assert components._is_widget_effectively_visible(leaf) is True

    sm = ScreenManager(size=(360, 640))
    s_home = Screen(name="home", size=(360, 640))
    s_pod = Screen(name="podcasts", size=(360, 640))
    sm.add_widget(s_home)
    sm.add_widget(s_pod)
    sm.current = "home"
    pod_widget = Widget(size=(200, 40))
    s_pod.add_widget(pod_widget)
    assert components._is_widget_effectively_visible(pod_widget) is False
    home_widget = Widget(size=(200, 40))
    s_home.add_widget(home_widget)
    assert components._is_widget_effectively_visible(home_widget) is True


def test_sync_widget_animations():
    """Test sync_widget_animations pauses and resumes real animation widgets."""
    import views.components as components
    from kivy.uix.widget import Widget

    root = Widget(size=(360, 640))
    marquee = components.MarqueeLabel(text="A" * 80, size_hint=(None, None), size=(120, 30))
    shimmer = components.ShimmerLoading(size_hint=(None, None), size=(120, 30))
    yt_loading = components.YouTubeLoadingCircle(size_hint=(None, None), size=(32, 32))
    root.add_widget(marquee)
    root.add_widget(shimmer)
    root.add_widget(yt_loading)

    assert marquee._should_animate() is True
    assert shimmer._should_animate() is True
    assert yt_loading._should_animate() is True

    processed = components.sync_widget_animations(root, paused=True)
    assert processed == 3
    assert marquee._should_animate() is False
    assert shimmer._should_animate() is False
    assert yt_loading._should_animate() is False

    components.sync_widget_animations(root, paused=False)
    assert marquee._should_animate() is True
    assert shimmer._should_animate() is True
    assert yt_loading._should_animate() is True

    marquee._stop_anim()
    shimmer._stop_anim()
    yt_loading._stop_anims()


def test_marquee_label_visibility_sync():
    """Test real MarqueeLabel stops animation when collapsed/hidden (e.g. mini_player)."""
    from kivy.clock import Clock
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.widget import Widget
    import views.components as components

    root = Widget(size=(360, 640))
    container = BoxLayout(size_hint=(None, None), size=(340, 60))
    label = components.MarqueeLabel(text="Very Long Song Title " * 4, size_hint=(None, None), size=(140, 30))
    container.add_widget(label)
    root.add_widget(container)

    label._update_marquee(0)
    Clock.tick()
    assert label._anim is not None, "Overflowing visible MarqueeLabel should start animation"

    container.opacity = 0
    container.disabled = True
    components.sync_widget_animations(root, paused=False)
    Clock.tick()
    assert label._should_animate() is False
    assert label._anim is None, "Hidden container must stop MarqueeLabel animation"


def test_shimmer_loading_visibility_sync():
    """Test real ShimmerLoading stops when parent Screen is not ScreenManager.current."""
    from kivy.clock import Clock
    from kivy.uix.screenmanager import ScreenManager, Screen
    from views.components import ShimmerLoading

    sm = ScreenManager(size=(360, 640))
    home = Screen(name="home", size=(360, 640))
    podcasts = Screen(name="podcasts", size=(360, 640))
    shimmer = ShimmerLoading(size_hint=(None, None), size=(200, 30))
    podcasts.add_widget(shimmer)
    sm.add_widget(home)
    sm.add_widget(podcasts)

    sm.current = "podcasts"
    shimmer._sync_anim_state()
    Clock.tick()
    assert shimmer._anim is not None

    sm.current = "home"
    shimmer._sync_anim_state()
    assert shimmer._anim is None, "Offscreen Screen must stop ShimmerLoading animation"


def test_youtube_loading_circle_visibility_sync():
    """Test real YouTubeLoadingCircle stops when ancestor is disabled or paused."""
    from kivy.clock import Clock
    from kivy.uix.widget import Widget
    import views.components as components

    root = Widget(size=(360, 640))
    overlay = Widget(size=(100, 100))
    yt = components.YouTubeLoadingCircle(size_hint=(None, None), size=(32, 32), active=True)
    overlay.add_widget(yt)
    root.add_widget(overlay)

    yt._sync_anim_state()
    Clock.tick()
    assert yt._anim_rot is not None

    overlay.disabled = True
    yt._sync_anim_state()
    assert yt._anim_rot is None
    yt._stop_anims()


def test_navigation_coordinator_sync_called():
    """Test NavigationCoordinator calls sync_widget_animations on screen switch."""
    from types import SimpleNamespace
    from unittest.mock import patch
    from kivy.uix.screenmanager import ScreenManager, Screen
    from kivy.uix.widget import Widget
    from app_core.navigation_coordinator import NavigationCoordinator

    sm = ScreenManager(size=(360, 640))
    sm.add_widget(Screen(name="home", size=(360, 640)))
    sm.add_widget(Screen(name="search", size=(360, 640)))
    root = Widget(size=(360, 640))
    root.ids = {"screen_manager": sm}
    root.add_widget(sm)

    fake_app = SimpleNamespace(
        root=root,
        transition_in_progress=False,
        sync_nav_bar=lambda *_a, **_kw: None,
        catalog=SimpleNamespace(prepare_screen=lambda *_a, **_kw: None),
        apply_dynamic_theme=lambda *_a, **_kw: None,
        screen_history=[],
        is_switching=False,
        navigation_history=[],
        _back_transition=False,
    )
    coordinator = NavigationCoordinator(app=fake_app)

    with patch("app_core.navigation_coordinator.sync_widget_animations") as mock_sync:
        coordinator.switch_screen("search")
        paused_flags = [
            c.kwargs.get("paused") if "paused" in c.kwargs else c.args[1]
            for c in mock_sync.call_args_list
        ]
        assert True in paused_flags and False in paused_flags


def test_lifecycle_animation_sync():
    """Test ApplicationLifecycle pauses/resumes animations on pause/resume."""
    from types import SimpleNamespace
    from unittest.mock import patch
    from kivy.uix.widget import Widget
    from app_core.lifecycle import ApplicationLifecycle

    root = Widget(size=(360, 640))
    fake_app = SimpleNamespace(
        root=root,
        player_controller=None,
        theme_cls=SimpleNamespace(backgroundColor=(0.98, 0.98, 0.98, 1.0)),
    )
    lifecycle = ApplicationLifecycle(app=fake_app)

    with patch("app_core.lifecycle.sync_widget_animations") as mock_sync,          patch("app_core.lifecycle.get_android_system_state", side_effect=RuntimeError("no_android")):
        lifecycle.on_pause()
        assert any(c.kwargs.get("paused") is True for c in mock_sync.call_args_list)
        lifecycle._repaint_after_resume()
        assert any(c.kwargs.get("paused") is False for c in mock_sync.call_args_list)


def main() -> int:
    print("[TEST] OI-059..OI-066 Wave 1-4 regressions")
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
    check("OI-060 search pill full layout containment", test_searchscreen_layout_geometry_search_pill)
    check("OI-066 _is_widget_effectively_visible helper", test_is_widget_effectively_visible)
    check("OI-066 sync_widget_animations pauses/resumes", test_sync_widget_animations)
    check("OI-066 MarqueeLabel respects visibility", test_marquee_label_visibility_sync)
    check("OI-066 ShimmerLoading respects visibility", test_shimmer_loading_visibility_sync)
    check("OI-066 YouTubeLoadingCircle respects visibility", test_youtube_loading_circle_visibility_sync)
    check("OI-066 NavigationCoordinator calls sync on switch", test_navigation_coordinator_sync_called)
    check("OI-066 Lifecycle pauses/resumes animations", test_lifecycle_animation_sync)

    if FAILURES:
        print(f"\n[FAILED] {len(FAILURES)} check(s) failed")
        for name, exc in FAILURES:
            print(f"  - {name}: {exc}")
        return 1
    print("\n[ALL PASSED] 35/35 OI-059..OI-066 Wave 1-4 checks succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
