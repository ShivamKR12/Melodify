"""OI-032: playlist screen data population is async and never network-scrapes.

Covers the DatabaseWorker routing helper (no yt-dlp fallback for arbitrary
playlist names), the local dynamic routing, and the coordinator's immediate
loading placeholder + generation-guarded callback contract.
"""

from __future__ import annotations

import os
import sys
import time
import types
import unittest
from unittest import mock

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")
os.environ.setdefault("KIVY_NO_ARGS", "1")

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from models import database as db  # noqa: E402
from models.track_model import PlaylistModel, TrackModel  # noqa: E402
from app_core import playlist_options_coordinator as coord_mod  # noqa: E402


def _seed_row(video_id: str, title: str = "Seed") -> dict:
    return {
        "video_id": video_id,
        "title": title,
        "artist": "Artist",
        "url": f"https://example.invalid/{video_id}",
        "local_path": "",
        "duration": 120,
        "artwork": "album_art.png",
        "media_type": "song",
        "is_favorite": 0,
    }


class ActivePlaylistQueryTests(unittest.TestCase):
    def setUp(self) -> None:
        db.init_db()
        db.flush_db_writes()
        db.add_playlist("Offline Songs")
        payload = _seed_row("oi032_offline_1")
        payload.pop("is_favorite", None)
        db.add_track(**payload)
        db.add_track_to_playlist("Offline Songs", "oi032_offline_1")

    def test_arbitrary_playlist_name_never_calls_network_recommendation(self) -> None:
        with mock.patch(
            "services.recommendation_engine.DynamicRecommendationEngine.get_dynamic_playlist",
            side_effect=AssertionError("network recommendation must not run"),
        ):
            rows = db.get_active_playlist_tracks_async("Offline Songs").result(timeout=15)
        ids = [r["video_id"] for r in rows]
        self.assertIn("oi032_offline_1", ids)
        row = next(r for r in rows if r["video_id"] == "oi032_offline_1")
        self.assertIn("is_favorite", row)
        self.assertIsNotNone(row["is_favorite"])

    def test_local_dynamic_names_still_route_through_dynamic_helper(self) -> None:
        calls = []

        def _fake_dynamic(name):
            calls.append(name)
            return [_seed_row("oi032_dyn_1", "Dynamic")]

        with mock.patch.object(db, "get_dynamic_playlist_tracks", _fake_dynamic):
            rows = db.get_active_playlist_tracks_async("On Repeat").result(timeout=15)

        self.assertEqual(calls, ["On Repeat"])
        self.assertEqual([r["video_id"] for r in rows], ["oi032_dyn_1"])


class _FakeTrackList:
    def __init__(self) -> None:
        self.data = [{"title": "Stale"}]


class _FakePlaylistScreen:
    def __init__(self) -> None:
        self.ids = {"playlist_tracks_list": _FakeTrackList()}


class _FakeScreenManager:
    def __init__(self) -> None:
        self.screen = _FakePlaylistScreen()

    def get_screen(self, name):  # noqa: ANN001
        assert name == "playlist"
        return self.screen


class _FakeApp:
    def __init__(self, playlist_name: str) -> None:
        self.active_playlist_name = playlist_name
        self.active_playlist_tracks = [object()]
        self.active_playlist_info = "old"
        self.active_playlist_artwork = "old.png"
        self.playlist_model = PlaylistModel(auto_load=False)
        self.cache_dir = "cache"
        self.on_artwork_downloaded = lambda *a, **k: None
        self.fetch_calls = []
        self._screen_manager = _FakeScreenManager()
        self.root = types.SimpleNamespace(ids=types.SimpleNamespace(screen_manager=self._screen_manager))

    def _fetch_playlist_tracks_async(self, name: str) -> None:
        self.fetch_calls.append(name)

    @property
    def playlist_screen(self) -> _FakePlaylistScreen:
        return self._screen_manager.screen


def _patch_async_loader(callback_holder: list):
    def _fake(playlist_name, callback=None):
        callback_holder.append((playlist_name, callback))
        return None

    def _resolve(name, fallback):
        if name == "get_active_playlist_tracks_async":
            return _fake
        if name == "ensure_artworks_downloaded":
            return lambda *a, **k: None
        return fallback

    return mock.patch.object(coord_mod, "resolve_symbol", _resolve)


class SyncActivePlaylistScreenTests(unittest.TestCase):
    def test_first_paint_is_loading_and_rows_apply_on_callback(self) -> None:
        app = _FakeApp("Offline Songs")
        coordinator = coord_mod.PlaylistOptionsCoordinator(app)
        holders: list = []
        resolve_patch = _patch_async_loader(holders)
        with resolve_patch:
            start = time.perf_counter()
            coordinator.sync_active_playlist_screen()
            self.assertLess(time.perf_counter() - start, 0.5)

            self.assertEqual(holders[0][0], "Offline Songs")
            self.assertEqual(app.active_playlist_info, "Loading...")
            self.assertEqual(app.active_playlist_tracks, [])
            self.assertEqual(app.playlist_screen.ids["playlist_tracks_list"].data, [])

            rows = [_seed_row("oi032_row_1", "First"), _seed_row("oi032_row_2", "Second")]
            holders[0][1](rows)

        self.assertEqual(app.active_playlist_info, "2 tracks")
        self.assertEqual([t.video_id for t in app.active_playlist_tracks], ["oi032_row_1", "oi032_row_2"])
        self.assertEqual(len(app.playlist_screen.ids["playlist_tracks_list"].data), 2)
        self.assertEqual(app.fetch_calls, [])

    def test_superseded_generation_callback_is_ignored(self) -> None:
        app = _FakeApp("Offline Songs")
        coordinator = coord_mod.PlaylistOptionsCoordinator(app)
        holders: list = []
        resolve_patch = _patch_async_loader(holders)
        with resolve_patch:
            coordinator.sync_active_playlist_screen()
            coordinator.sync_active_playlist_screen()
            # The first (stale) worker completes after the second selection.
            holders[0][1]([_seed_row("oi032_stale")])
            self.assertEqual(app.active_playlist_info, "Loading...")
            self.assertEqual(app.active_playlist_tracks, [])

            holders[1][1]([_seed_row("oi032_fresh")])
        self.assertEqual(app.active_playlist_info, "1 tracks")
        self.assertEqual([t.video_id for t in app.active_playlist_tracks], ["oi032_fresh"])

    def test_sparse_curated_category_supplements_in_background_only(self) -> None:
        app = _FakeApp("Top Charts")
        coordinator = coord_mod.PlaylistOptionsCoordinator(app)
        holders: list = []
        resolve_patch = _patch_async_loader(holders)
        with resolve_patch:
            coordinator.sync_active_playlist_screen(supplement_sparse=True)
            holders[0][1]([_seed_row("oi032_chart_1")])
        self.assertEqual(app.fetch_calls, ["Top Charts"])

    def test_playlist_model_cache_track_skips_duplicate_video_ids(self) -> None:
        model = PlaylistModel(auto_load=False)
        model.cache_track(TrackModel.from_dict(_seed_row("dup_1")))
        model.cache_track(TrackModel.from_dict(_seed_row("dup_1")))
        model.cache_track(TrackModel.from_dict(_seed_row("dup_2")))
        self.assertEqual([t.video_id for t in model.tracks], ["dup_1", "dup_2"])


if __name__ == "__main__":
    unittest.main()
