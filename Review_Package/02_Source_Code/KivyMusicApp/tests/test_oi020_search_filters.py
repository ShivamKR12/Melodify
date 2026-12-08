"""OI-020 / DEC-025 contracts: foreign-OS DB isolation + Search filter UX."""
import os
import sqlite3
import sys
import unittest

os.environ["KIVY_HEADLESS"] = "1"
os.environ["KIVY_NO_ARGS"] = "1"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from kivy.clock import Clock

from app_core.search_coordinator import SearchCoordinator
from models.database import is_foreign_os_local_path, prune_foreign_os_local_tracks


class DummyApp:
    def __init__(self):
        self.search_history_visible = False
        self.root = None


class TestForeignOsPathGuard(unittest.TestCase):
    def test_windows_paths_are_foreign_on_posix(self):
        self.assertTrue(is_foreign_os_local_path(r"C:\Music\song.mp3", target_os="posix"))
        self.assertTrue(is_foreign_os_local_path(r"\\server\share\song.mp3", target_os="posix"))
        self.assertFalse(is_foreign_os_local_path("/storage/emulated/0/song.mp3", target_os="posix"))

    def test_android_paths_are_foreign_on_windows(self):
        self.assertTrue(is_foreign_os_local_path("/storage/emulated/0/song.mp3", target_os="nt"))
        self.assertTrue(is_foreign_os_local_path("content://media/123", target_os="nt"))
        self.assertFalse(is_foreign_os_local_path(r"C:\Music\song.mp3", target_os="nt"))

    def test_prune_removes_foreign_local_rows_only(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE tracks (video_id TEXT, local_path TEXT)")
        conn.execute("CREATE TABLE playlist_tracks (video_id TEXT)")
        conn.executemany(
            "INSERT INTO tracks VALUES (?, ?)",
            [
                ("loc_bad", r"C:\Music\song.mp3"),
                ("yt_good", "/storage/emulated/0/song.mp3"),
                ("loc_good", "/storage/emulated/0/local.mp3"),
            ],
        )
        conn.execute("INSERT INTO playlist_tracks VALUES ('loc_bad')")
        conn.commit()
        removed = prune_foreign_os_local_tracks(conn, target_os="posix")
        self.assertEqual(removed, 1)
        rows = {r[0]: r[1] for r in conn.execute("SELECT video_id, local_path FROM tracks")}
        self.assertNotIn("loc_bad", rows)
        self.assertEqual(rows["yt_good"], "/storage/emulated/0/song.mp3")
        self.assertEqual(rows["loc_good"], "/storage/emulated/0/local.mp3")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM playlist_tracks").fetchone()[0], 0)
        conn.close()


class TestSearchFocusGating(unittest.TestCase):
    def test_focus_shows_history_and_blur_collapses_after_grace(self):
        coord = SearchCoordinator(DummyApp())
        coord._history_cache = ["lofi beats"]
        coord.on_search_focus_change(True)
        self.assertTrue(coord.app.search_history_visible)
        coord.on_search_focus_change(False)
        self.assertTrue(coord.app.search_history_visible, "grace timer keeps rows tappable on blur")
        for _ in range(30):
            Clock.tick()
        self.assertFalse(coord.app.search_history_visible)

    def test_refocus_cancels_pending_collapse(self):
        coord = SearchCoordinator(DummyApp())
        coord._history_cache = ["lofi beats"]
        coord.on_search_focus_change(True)
        coord.on_search_focus_change(False)
        coord.on_search_focus_change(True)
        for _ in range(30):
            Clock.tick()
        self.assertTrue(coord.app.search_history_visible)


if __name__ == "__main__":
    unittest.main(verbosity=2)
