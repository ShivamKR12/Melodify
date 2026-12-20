"""Regression battery for the ten user-reported issues (OI-048..OI-058).

Covers the headless-verifiable half of the fixes:

* script detection + mixed-script Kivy markup (lyrics/title tofu),
* script-aware LRCLIB candidate selection + stale-cache invalidation,
* swipe-vs-tap arbitration on every tappable row/card,
* queue context passed from a RecycleView into the player queue,
* dismissal invalidating a pending optimistic play and stopping audio,
* Library -> Playlists filtering and empty-state behaviour,
* search field state-layer reset on blur,
* Android transparent system bars (mocked JNI bridge; desktop no-op).

Run: ``python tests/test_oi048_oi058_user_reports.py``
"""

import os
import sys
import tempfile

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")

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


# --------------------------------------------------------------------------- #
# 1. Unicode script detection + mixed-script markup
# --------------------------------------------------------------------------- #
def test_script_detection_and_markup():
    from utils.script_text import (
        build_script_markup,
        dominant_script,
        native_script_profile,
        script_of_char,
    )

    assert script_of_char("A") == "latin"
    assert script_of_char("क") == "devanagari"
    assert script_of_char("ਗ") == "gurmukhi"
    assert script_of_char("你") == "cjk"
    assert script_of_char("!") is None
    assert dominant_script("Tere Naal", exclude_latin=True) is None
    assert native_script_profile("Kesariya केसरिया") == {"devanagari": 7}

    aliases = {"gurmukhi": "AppScript_gurmukhi", "devanagari": None}
    text = "Tere Naal ਤੇਰੇ ਨਾਲ"
    markup = build_script_markup("Tere Naal", lambda s: aliases.get(s))
    assert markup == "Tere Naal", markup
    mixed = build_script_markup("Tere Naal ਤੇਰੇ ਨਾਲ", lambda s: aliases.get(s))
    assert "[font=AppScript_gurmukhi]ਤੇਰੇ ਨਾਲ[/font]" in mixed, mixed
    # Brackets/ampersands must not be parsed as Kivy markup tags.
    escaped = build_script_markup("a [b] & c", lambda s: None)
    assert escaped == "a &bl;b&br; &amp; c", escaped


# --------------------------------------------------------------------------- #
# 2. Lyrics script-aware selection + cache invalidation
# --------------------------------------------------------------------------- #
def test_lyrics_prefers_native_script():
    from services import lyrics_service as ls

    native = {
        "trackName": "केसरिया",
        "artistName": "प्रीतम",
        "duration": 173,
        "plainLyrics": "मुझको इतना बताये कोई कैसे तुझसे दिल ना लगाये कोई",
        "syncedLyrics": "[00:02.00] मुझको इतना बताये कोई\n[00:10.00] कैसे तुझसे दिल ना लगाये कोई",
    }
    latin = {
        "trackName": "Kesariya",
        "artistName": "Pritam",
        "duration": 173,
        "plainLyrics": "Tell me how do I stop my heart from falling for you",
        "syncedLyrics": None,
    }
    original = ls._http_get_json
    try:
        ls._http_get_json = lambda *a, **k: [latin, native]
        result = ls.fetch_lyrics_sync("केसरिया", "प्रीतम", duration=173)
    finally:
        ls._http_get_json = original
    assert "मुझको" in result.plain, result.plain

    # With no native candidate available the Latin one is still useful.
    try:
        ls._http_get_json = lambda *a, **k: [latin]
        fallback = ls.fetch_lyrics_sync("केसरिया", "प्रीतम", duration=173)
    finally:
        ls._http_get_json = original
    assert "Tell me how" in fallback.plain, fallback.plain


def test_lyrics_cache_script_mismatch_refetch_and_fallback():
    from services import lyrics_service as ls

    with tempfile.TemporaryDirectory() as cache_dir:
        # Old cached copy: English translation of a Hindi track.
        ls.save_cached_lyrics(
            "native01",
            "Tell me how do I stop my heart from falling for you",
            None,
            cache_dir,
        )
        native_item = {
            "trackName": "केसरिया",
            "artistName": "प्रीतम",
            "duration": 173,
            "plainLyrics": "मुझको इतना बताये कोई",
            "syncedLyrics": "[00:02.00] मुझको इतना बताये कोई",
        }
        original = ls._http_get_json
        try:
            ls._http_get_json = lambda *a, **k: [native_item]
            refreshed = ls.fetch_lyrics_sync(
                "केसरिया", "प्रीतम", video_id="native01", cache_dir=cache_dir, duration=173
            )
            assert "मुझको" in refreshed.plain, refreshed.plain
        finally:
            ls._http_get_json = original

        # Network cannot find anything: the stale cache is still better than
        # "No lyrics found".
        ls.save_cached_lyrics("native02", "Tell me how do I stop my heart", None, cache_dir)
        try:
            ls._http_get_json = lambda *a, **k: []
            fallback = ls.fetch_lyrics_sync(
                "केसरिया", "प्रीतम", video_id="native02", cache_dir=cache_dir, duration=173
            )
        finally:
            ls._http_get_json = original
        assert "Tell me how" in fallback.plain, fallback.plain


# --------------------------------------------------------------------------- #
# 3. Swipe vs tap arbitration
# --------------------------------------------------------------------------- #
def test_tap_slop_guard():
    from types import SimpleNamespace

    from views.components import _drag_release
    from utils.interaction_state import tap_was_drag

    tap = SimpleNamespace(opos=(100.0, 100.0), x=104.0, y=103.0)
    assert tap_was_drag(tap) is False
    scroll = SimpleNamespace(opos=(100.0, 100.0), x=100.0, y=40.0)
    assert tap_was_drag(scroll) is True
    swipe = SimpleNamespace(opos=(100.0, 100.0), x=40.0, y=100.0)
    assert tap_was_drag(swipe) is True
    assert tap_was_drag(None) is False

    widget = SimpleNamespace(last_touch=scroll)
    assert _drag_release(widget) is True
    widget.last_touch = tap
    assert _drag_release(widget) is False

    # Every tappable card/row class must carry the guard, otherwise a vertical
    # library scroll still opens the player.
    import inspect

    import views.components as components

    guarded = inspect.getsource(components).count("if _drag_release(self):")
    assert guarded >= 8, f"only {guarded} row/card release handlers are drag-guarded"


# --------------------------------------------------------------------------- #
# 4. Queue context from the tapped RecycleView
# --------------------------------------------------------------------------- #
class _FakePlaylistModel:
    def __init__(self):
        self.tracks = []

    def add_track(self, track):
        self.tracks.append(track)


class _FakePlayerController:
    def __init__(self):
        self.calls = []
        self.queue = []
        self.active_track = None

    def set_custom_queue(self, tracks, start_track=None):
        self.calls.append(("set_custom_queue", list(tracks), start_track))
        self.queue = list(tracks)
        self.active_track = start_track

    def set_track(self, track):
        self.calls.append(("set_track", track))
        self.active_track = track

    def play(self):
        self.calls.append(("play",))

    def stop(self):
        self.calls.append(("stop",))
        self.active_track = None


class _FakeApp:
    def __init__(self):
        self.playlist_model = _FakePlaylistModel()
        self.player_controller = _FakePlayerController()
        self.active_playlist_tracks = []
        self.mini_player_visible = False
        self.mini_player_dismissed = False
        self.screen = None
        self.queue_sheet = None

    def ensure_player_carousel(self):
        return None

    def switch_screen(self, name):
        self.screen = name

    def sync_player_carousel_track(self, track):
        return None

    def prewarm_queue_sheet(self, *args):
        return None


def _track(video_id, title):
    from types import SimpleNamespace

    return SimpleNamespace(
        video_id=video_id,
        title=title,
        artist="Artist",
        duration=180.0,
        formatted_duration="03:00",
        album_art="album_art.png",
        is_downloaded=False,
        is_favorite=False,
    )


def test_queue_context_from_shelf():
    from app_core.playback_ui_coordinator import PlaybackUICoordinator

    app = _FakeApp()
    coord = PlaybackUICoordinator(app)
    tracks = [_track("a", "A"), _track("b", "B"), _track("c", "C")]
    coord._complete_play_selected_track(tracks[1], queue=tracks, intent=None)

    custom = [c for c in app.player_controller.calls if c[0] == "set_custom_queue"]
    assert custom, app.player_controller.calls
    _, queued, start = custom[0]
    assert len(queued) == 3, queued
    assert start is tracks[1]
    assert [t.video_id for t in queued] == ["a", "b", "c"], queued
    assert ("set_track", tracks[1]) in app.player_controller.calls
    assert ("play",) in app.player_controller.calls


def test_single_track_falls_back_to_active_playlist():
    from app_core.playback_ui_coordinator import PlaybackUICoordinator

    app = _FakeApp()
    coord = PlaybackUICoordinator(app)
    playlist = [_track("a", "A"), _track("b", "B")]
    app.active_playlist_tracks = playlist
    tap = _track("b", "B")
    coord._complete_play_selected_track(tap, queue=[tap], intent=None)

    _, queued, start = [c for c in app.player_controller.calls if c[0] == "set_custom_queue"][0]
    assert len(queued) == 2, queued
    assert start.video_id == "b"


def test_dismiss_invalidates_pending_play_and_stops():
    from app_core.playback_ui_coordinator import PlaybackUICoordinator

    app = _FakeApp()
    coord = PlaybackUICoordinator(app)
    track = _track("a", "A")

    coord.play_selected_track(track)
    # User swipes the mini player away before the deferred continuation runs.
    coord.dismiss_mini_player()
    Clock.tick()

    calls = app.player_controller.calls
    assert ("stop",) in calls, calls
    assert not any(c[0] == "set_track" for c in calls), calls
    assert not any(c[0] == "play" for c in calls), calls


def test_queue_rows_do_not_stat_every_artwork():
    from types import SimpleNamespace

    import app_core.playback_ui_coordinator as puc

    class Box:
        data = None

    app = _FakeApp()
    app.queue_box = Box()
    coord = puc.PlaybackUICoordinator(app)
    tracks = [_track("a", "A"), _track("b", "B")]
    original = puc.os.path.exists

    def _forbidden(*_a, **_k):
        raise AssertionError("os.path.exists called on the main-thread queue builder")

    puc.os.path.exists = _forbidden
    try:
        coord._build_queue_rows(tracks, tracks[0])
    finally:
        puc.os.path.exists = original
    assert len(app.queue_box.data) == 2
    assert app.queue_box.data[0]["is_active"] is True
    assert isinstance(SimpleNamespace(), object)


# --------------------------------------------------------------------------- #
# 5. Library -> Playlists filtering
# --------------------------------------------------------------------------- #
def test_playlist_library_filter():
    from app_core.catalog_coordinator import CatalogCoordinator

    assert CatalogCoordinator.is_user_library_playlist("My Chill Roadtrip") is True
    assert CatalogCoordinator.is_user_library_playlist("Favorites", 34) is True
    assert CatalogCoordinator.is_user_library_playlist("Favorites", 0) is False
    assert CatalogCoordinator.is_user_library_playlist("Offline Songs", 121) is True
    assert CatalogCoordinator.is_user_library_playlist("Top Charts", 12) is False
    assert CatalogCoordinator.is_user_library_playlist("Dynamic_PL_1", 0) is False
    assert CatalogCoordinator.is_user_library_playlist("Dynamic Integration Playlist", 0) is False
    assert CatalogCoordinator.is_user_library_playlist("Quote ' OR '1'='1", 0) is False


# --------------------------------------------------------------------------- #
# 6. Search field feedback reset on blur
# --------------------------------------------------------------------------- #
def test_search_field_feedback_reset():
    from types import SimpleNamespace

    from app_core.search_coordinator import SearchCoordinator

    field = SimpleNamespace(_state=1.0, state_layer_color=[1, 1, 1, 0.4], hovering=True)
    screen = SimpleNamespace(ids={"search_input": field})

    class SM:
        def has_screen(self, name):
            return name == "search"

        def get_screen(self, name):
            return screen

    app = SimpleNamespace(root=SimpleNamespace(ids={"screen_manager": SM()}))
    coord = SearchCoordinator(app)
    coord.reset_search_field_feedback()
    assert field._state == 0.0, field._state
    assert list(field.state_layer_color) == [0, 0, 0, 0], field.state_layer_color
    assert field.hovering is False

    with open(os.path.join(REPO_ROOT, "views", "screens", "search.kv"), encoding="utf-8") as fh:
        kv = fh.read()
    # Physical-pixel radius mismatch: the old `self.height / 2` shrank the
    # focus pill on 2x devices; the card and field must share dp(28).
    field_block = kv.split("id: search_input", 1)[1][:1200]
    assert "radius: dp(28)" in field_block, field_block[:200]
    assert "radius: [self.height / 2" not in kv


# --------------------------------------------------------------------------- #
# 7. Transparent system bars (mocked JNI; desktop no-op)
# --------------------------------------------------------------------------- #
def test_android_system_ui_bridge():
    import services.android_system_ui as sui

    service = sui.AndroidSystemUi()
    assert service.apply((0.1, 0.1, 0.1, 1.0)) is False  # desktop no-op
    assert service.read_insets() == (0, 0, 0, 0, 0)
    service.refresh(None)
    assert sui._argb((1.0, 0.0, 0.0, 1.0)) == -0x10000
    assert -0x80000000 <= sui._argb((1.0, 1.0, 1.0, 1.0)) <= 0x7FFFFFFF

    class FakeBridge:
        def __init__(self):
            self.calls = []
            self.insets = [24, 48]

        def applyEdgeToEdge(self, activity, argb, light):
            assert -0x80000000 <= argb <= 0x7FFFFFFF
            self.calls.append((activity, argb, light))

        def getSystemBarInsetsPx(self, activity):
            return self.insets

    fake = FakeBridge()
    service._bridge = fake
    service._bridge_loaded = True
    service._activity = lambda: object()

    original_platform = sui.platform
    sui.platform = "android"
    try:
        assert service.apply((1.0, 0.0, 0.0, 1.0), light_icons=True) is True
        assert fake.calls and fake.calls[-1][1] == -0x10000
        assert fake.calls[-1][2] is True
        # Repeated identical refresh is coalesced (no per-theme-tick JNI call).
        before = len(fake.calls)
        assert service.apply((1.0, 0.0, 0.0, 1.0), light_icons=True) is True
        assert len(fake.calls) == before
        assert service.read_insets() == (24, 48, 0, 0, 0)

        fake.insets = [24, 400]  # stale/absurd nav-bar resource
        assert service.read_insets()[1] == 0

        # Refresh must publish insets onto the app (guards against 072ae4d regression).
        from types import SimpleNamespace

        import time

        fake.insets = [32, 48]
        app_stub = SimpleNamespace(
            theme_cls=SimpleNamespace(backgroundColor=(1, 1, 1, 1), theme_style="Light"),
            system_bar_top_px=0,
            system_bar_bottom_px=0,
        )
        service.refresh(app_stub, force=True)
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and app_stub.system_bar_top_px == 0:
            time.sleep(0.05)
            Clock.tick()
        assert app_stub.system_bar_top_px == 32, app_stub.system_bar_top_px
        assert app_stub.system_bar_bottom_px == 48, app_stub.system_bar_bottom_px
    finally:
        sui.platform = original_platform

    with open(os.path.join(REPO_ROOT, "views", "main.kv"), encoding="utf-8") as fh:
        main_kv = fh.read()
    assert "system_bar_top_px" in main_kv and "system_bar_bottom_px" in main_kv
    with open(os.path.join(REPO_ROOT, "main.py"), encoding="utf-8") as fh:
        main_py = fh.read()
    assert "system_bar_top_px = NumericProperty(0)" in main_py
    assert "system_bar_bottom_px = NumericProperty(0)" in main_py


# --------------------------------------------------------------------------- #
# 8. Media-button bridge (OI-054) - Java source contract
# --------------------------------------------------------------------------- #
def test_media_button_bridge_contract():
    from services.android_media_lifecycle import (
        ACTION_NEXT,
        ACTION_PLAY_PAUSE,
        ACTION_PREV,
        ACTION_STOP,
    )

    java_path = os.path.join(
        REPO_ROOT, "android_src", "org", "shivam", "music", "MediaSessionBridge.java"
    )
    with open(java_path, encoding="utf-8") as fh:
        src = fh.read()

    assert "import android.view.KeyEvent;" in src
    assert "public boolean onMediaButtonEvent(Intent mediaButtonIntent)" in src
    assert "KEYCODE_HEADSETHOOK" in src
    assert "KEYCODE_MEDIA_PLAY_PAUSE" in src
    assert "DOUBLE_TAP_MS" in src
    # Double tap -> next, single tap deferred then toggles.
    double_tap_block = src.split("double tap -> NEXT", 1)[0]
    assert "sendTransportBroadcast(appCtx, ACTION_NEXT, -1L)" in src.split("double tap -> NEXT", 1)[1]
    assert "postDelayed(pendingSingleTap, DOUBLE_TAP_MS)" in src
    assert double_tap_block  # keeps the split above meaningful
    # Different key inside the window must not drop the first press.
    assert "pendingSingleTap.run();" in src
    # Java action strings must match the Python broadcast receiver constants.
    for action in (ACTION_PLAY_PAUSE, ACTION_NEXT, ACTION_PREV, ACTION_STOP):
        assert f'"{action}"' in src, action


def test_home_shelf_opens_with_its_own_queue():
    from types import SimpleNamespace

    from app_core.catalog_coordinator import CatalogCoordinator

    store = {}

    class Shelf:
        data = [
            {"track_obj": _track("a", "A")},
            {"track_obj": _track("b", "B")},
            {"track_obj": _track("c", "C")},
        ]

    class SM:
        def get_screen(self, name):
            return SimpleNamespace(ids={"quick_picks_list": Shelf()})

    class App:
        root = SimpleNamespace(ids=SimpleNamespace(screen_manager=SM()))
        active_playlist_tracks = []

        def play_selected_track(self, track, queue=None):
            store["track"] = track
            store["queue"] = queue

    app = App()
    CatalogCoordinator(app).play_home_shelf("quick_picks_list")
    assert store["track"].video_id == "a"
    assert [t.video_id for t in store["queue"]] == ["a", "b", "c"]
    assert app.active_playlist_tracks is store["queue"]

    # Guard real device regressions: Up Next count property reactivity + TrackModel import.
    from controllers.player_controller import PlayerController

    pc = PlayerController()
    assert pc.queue_count == 0
    pc.set_custom_queue(store["queue"], start_track=store["track"])
    assert pc.queue_count == 3
    with open(os.path.join(REPO_ROOT, "views", "screens", "player.kv"), encoding="utf-8") as fh:
        player_kv = fh.read()
    assert "app.player_controller.queue_count" in player_kv
    assert "len(app.player_controller.queue)" not in player_kv

    fallback_track = CatalogCoordinator(app).get_track_object_from_row(
        {"title": "Fallback Song", "artist": "Artist", "video_id": "v_fb"}
    )
    assert fallback_track.video_id == "v_fb"


# --------------------------------------------------------------------------- #
def run_test():
    print("\n[TEST] OI-048..OI-058 user-reported regressions")
    check("Unicode script detection & markup", test_script_detection_and_markup)
    check("Lyrics prefers native script", test_lyrics_prefers_native_script)
    check("Lyrics stale cache handling", test_lyrics_cache_script_mismatch_refetch_and_fallback)
    check("Swipe vs tap slop guard", test_tap_slop_guard)
    check("Queue context from tapped shelf", test_queue_context_from_shelf)
    check("Single-track queue falls back to playlist", test_single_track_falls_back_to_active_playlist)
    check("Dismiss invalidates pending play", test_dismiss_invalidates_pending_play_and_stops)
    check("Queue rows avoid per-row os.stat", test_queue_rows_do_not_stat_every_artwork)
    check("Library playlists filter", test_playlist_library_filter)
    check("Search field feedback reset", test_search_field_feedback_reset)
    check("Android transparent system bars", test_android_system_ui_bridge)
    check("Media-button bridge contract", test_media_button_bridge_contract)
    check("Home shelf opens its own queue", test_home_shelf_opens_with_its_own_queue)

    if FAILURES:
        print(f"\n[FAILED] {len(FAILURES)} check(s) failed:")
        for name, exc in FAILURES:
            print(f"  - {name}: {exc!r}")
        return 1
    print("\n[ALL PASSED] 13/13 OI-048..OI-058 regression checks succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(run_test())
