"""Performance-principles regression suite (2026-12-01).

Covers the safe improvements derived from the responsiveness/frame-pacing study:

1. AnimatedBackground reuses one preallocated vertex buffer instead of building
   ~81 sub-lists on the UI thread every tick, with byte-for-byte identical output.
2. Telemetry records 120 Hz (8.33 ms) and 144 Hz (6.94 ms) frame budgets in
   addition to the existing 60 Hz counters.
3. Home DB prefetch includes the two shelves that used to read SQLite on the UI
   thread (forgotten favorites, daily mix).
4. Late results from an older search query are ignored.
5. Search suggestions read an in-memory history cache, never SQLite.
"""
import os
import sys
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from views.components import AnimatedBackground
from services.telemetry_service import PerformanceTelemetry
from app_core.catalog_coordinator import CatalogCoordinator
from app_core.search_coordinator import SearchCoordinator
from models import database as db_mod


class _Ids(dict):
    """Kivy-like ids mapping that also supports attribute access."""

    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc


def _reference_gradient_vertices(bg, t):
    """Independent reimplementation of the pre-refactor gradient formulas."""
    w, h = max(10, bg.width), max(10, bg.height)
    ox, oy = bg.x, bg.y
    c1, c2, c3 = bg.color_primary, bg.color_secondary, bg.color_tertiary
    rot_x = 0.5 + 0.25 * __import__("math").sin(t * 0.6)
    rot_y = 0.5 + 0.25 * __import__("math").cos(t * 0.5)
    out = []
    for r in range(bg.rows + 1):
        v = r / bg.rows
        for c in range(bg.cols + 1):
            u = c / bg.cols
            import math

            dist = math.hypot(u - rot_x, v - rot_y)
            blend = max(0.0, min(1.0, 1.0 - dist))
            out.extend([
                ox + u * w,
                oy + v * h,
                c1[0] * u + c2[0] * (1.0 - u),
                c2[1] * v + c3[1] * (1.0 - v),
                c3[2] * blend + c1[2] * (1.0 - blend),
                0.50,
            ])
    return out


def test_animated_background_reuses_vertex_buffer():
    bg = AnimatedBackground(size=(360, 640), pos=(0, 0))
    assert len(bg._grid_uv) == (bg.cols + 1) * (bg.rows + 1)
    assert len(bg._vertex_buf) == len(bg._grid_uv) * 6

    bg.variation = "gradient"
    bg._t = 1.0
    bg._tick(0.0)
    first = list(bg.mesh.vertices)
    assert len(first) == len(bg._vertex_buf) == 486

    # The formulas and their ordering must be unchanged by the refactor.
    expected = _reference_gradient_vertices(bg, 1.0)
    assert len(first) == len(expected)
    assert all(abs(a - b) < 1e-9 for a, b in zip(first, expected, strict=True)), "vertex math changed"

    # Same buffer object is refilled; a copy is published so Kivy sees a change.
    buffer_id = id(bg._vertex_buf)
    bg._tick(0.0)
    assert id(bg._vertex_buf) == buffer_id
    assert list(bg.mesh.vertices) == first
    assert bg.mesh.vertices is not bg._vertex_buf
    print("[PASS] AnimatedBackground reuses one vertex buffer with identical output")


def test_high_refresh_frame_budgets():
    t = PerformanceTelemetry(start_monotonic=time.perf_counter() - 0.5, max_samples=100)
    for dt in (0.005, 0.0075, 0.008, 0.009, 0.020, 0.040):
        t.record_frame_dt(dt)
    fp = t.snapshot(sample_rss_now=False)["frame_pacing"]
    # >6.94: 7.5, 8, 9, 20, 40 = 5 (the 5 ms frame is under every budget)
    assert fp["missed_7ms_count"] == 5, fp
    # >8.33: 9, 20, 40 = 3
    assert fp["missed_8ms_count"] == 3, fp
    # >16.67: 20, 40 = 2; >33.33: 40 = 1
    assert fp["missed_16ms_count"] == 2, fp
    assert fp["jank_33ms_count"] == 1, fp
    assert "missed_8ms_pct" in fp and "missed_7ms_pct" in fp, fp
    print("[PASS] Telemetry records 120 Hz / 144 Hz frame budgets")


def test_home_prefetch_includes_ui_thread_shelves():
    forgotten = [{"artist": "F"}]
    daily = [{"artist": "D"}]
    mock_forgotten = MagicMock(return_value=forgotten)
    mock_daily = MagicMock(return_value=daily)
    import app_core.catalog_coordinator as cc_mod
    orig_rs = cc_mod.resolve_symbol

    def _patched_rs(name, fallback):
        if name == "get_forgotten_favorites":
            return mock_forgotten
        if name == "get_daily_mix":
            return mock_daily
        return orig_rs(name, fallback)

    with patch.object(db_mod, "get_forgotten_favorites", mock_forgotten), \
         patch.object(db_mod, "get_daily_mix", mock_daily), \
         patch.object(cc_mod, "resolve_symbol", side_effect=_patched_rs):
        coord = CatalogCoordinator(SimpleNamespace())
        snapshot = coord.prefetch_home_db()
    assert snapshot["forgotten"] == forgotten
    assert snapshot["daily_mix"] == daily
    mock_forgotten.assert_called_once_with(15)
    mock_daily.assert_called_once_with(15)
    print("[PASS] Home prefetch covers forgotten favorites and daily mix")


def test_stale_search_results_are_ignored():
    results_rv = SimpleNamespace(data=[])
    status = SimpleNamespace(text="")
    screen = SimpleNamespace(ids=_Ids(
        search_results_list=results_rv,
        search_status_label=status,
    ))
    sm = SimpleNamespace(get_screen=lambda name: screen)
    app = SimpleNamespace(
        root=SimpleNamespace(ids=_Ids(screen_manager=sm)),
        search_loading=True,
        search_state="results",
    )
    coord = SearchCoordinator(app)
    coord._search_query = "new query"

    # An older request finishing late must not overwrite the newer state.
    coord.on_search_results([{"title": "stale", "video_id": "old"}], "old query")
    assert results_rv.data == [], results_rv.data
    assert app.search_loading is True, "stale result must not clear the newer loading flag"
    print("[PASS] Late search responses from older queries are ignored")


def test_suggestions_use_in_memory_history_cache():
    suggestions = SimpleNamespace(data=[])
    screen = SimpleNamespace(ids=_Ids(search_suggestions_list=suggestions))
    sm = SimpleNamespace(get_screen=lambda name: screen)
    app = SimpleNamespace(
        root=SimpleNamespace(ids=_Ids(screen_manager=sm)),
        search_state="suggestions",
        playlist_model=SimpleNamespace(tracks=[]),
    )
    coord = SearchCoordinator(app)
    coord._history_cache = ["alpha beta", "alphabet", "other"]

    with patch.object(
        db_mod,
        "get_search_history",
        MagicMock(side_effect=AssertionError("SQLite read on keystroke path")),
    ) as mock_hist:
        coord._compute_suggestions("alpha")

    assert mock_hist.call_count == 0
    assert suggestions.data == [
        {"text": "alpha beta", "query": "alpha beta"},
        {"text": "alphabet", "query": "alphabet"},
    ], suggestions.data
    print("[PASS] Suggestions come from memory, never SQLite")


def test_home_ui_snapshot_roundtrip():
    quick_picks = SimpleNamespace(data=[{"title": "Snap Song", "artist": "Artist A", "artwork": "album_art.png", "track_obj": SimpleNamespace(to_dict=lambda: {"title": "Snap Song", "artist": "Artist A", "url": "http://x", "video_id": "v1"})}])
    mood_list = SimpleNamespace(data=[{"name": "Focus", "subtitle": "Deep", "artwork": "album_art.png"}])
    kicker = SimpleNamespace(text="FRESH")
    home = SimpleNamespace(ids=_Ids(quick_picks_list=quick_picks, mood_playlists_list=mood_list, quick_picks_kicker=kicker))
    sm = SimpleNamespace(get_screen=lambda name: home)
    app = SimpleNamespace(
        root=SimpleNamespace(ids=_Ids(screen_manager=sm)),
        home_greeting="",
        get_greeting=lambda: "Good evening",
    )
    coord = CatalogCoordinator(app)
    stored = {}
    with patch.object(db_mod, "save_cache_payload", side_effect=lambda k, v: stored.update({k: v})), \
         patch.object(db_mod, "load_cache_payload", side_effect=lambda k: stored.get(k)), \
         patch("app_core.catalog_coordinator.threading.Thread", side_effect=lambda target, **kw: SimpleNamespace(start=target)):
        coord.save_home_ui_snapshot(home)
        quick_picks.data = []
        mood_list.data = []
        restored = coord.restore_home_ui_snapshot()

    assert restored is True
    assert len(quick_picks.data) == 1
    assert quick_picks.data[0]["title"] == "Snap Song"
    assert quick_picks.data[0]["track_obj"].video_id == "v1"
    assert mood_list.data[0]["name"] == "Focus"
    print("[PASS] Home UI snapshot save/restore roundtrip hydrates shelves cleanly")


def test_lazy_listen_together_not_triggered_on_playback():
    from app_core.playback_ui_coordinator import PlaybackUICoordinator

    class _LazyApp:
        services = SimpleNamespace(_listen_together_service=None)
        player_controller = SimpleNamespace(active_track=None, is_playing=False)

        @property
        def listen_together_service(self):
            raise AssertionError("listen_together_service property must not be eagerly constructed")

    coord = PlaybackUICoordinator(_LazyApp())
    coord.on_player_playing_change(None, True)
    coord.broadcast_listen_together_state()
    print("[PASS] PlaybackUICoordinator skips uninitialized lazy ListenTogetherService")


def test_playlist_model_deferred_auto_load():
    from models import track_model as tm_mod

    with patch.object(tm_mod, "get_all_tracks", side_effect=AssertionError("DB read on auto_load=False")):
        pm = tm_mod.PlaylistModel(auto_load=False)
    assert pm.tracks == []
    print("[PASS] PlaylistModel(auto_load=False) skips eager SQLite read")


if __name__ == "__main__":
    test_animated_background_reuses_vertex_buffer()
    test_high_refresh_frame_budgets()
    test_home_prefetch_includes_ui_thread_shelves()
    test_stale_search_results_are_ignored()
    test_suggestions_use_in_memory_history_cache()
    test_home_ui_snapshot_roundtrip()
    test_lazy_listen_together_not_triggered_on_playback()
    test_playlist_model_deferred_auto_load()
    print("\n[ALL PASSED] Performance principles suite succeeded!")
