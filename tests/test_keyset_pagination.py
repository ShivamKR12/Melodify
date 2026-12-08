"""DEC-026 part 3: keyset pagination for large libraries.

Runs against the isolated per-worker DB provided by run_all_tests.py (or the
repo DB when run standalone). Inserts a few uniquely tagged tracks, then walks
pages and asserts stable order, no duplicates, and no dropped rows — including
the added_at tie case that OFFSET pagination would get wrong.
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("KIVY_HEADLESS", "1")
os.environ.setdefault("KIVY_NO_ARGS", "1")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from models import database as db

TAG = "keyset_test_"
ADDED = "2026-01-01 00:00:0%d"


class TestKeysetPagination(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_env_db = os.environ.get("MELODIFY_DB_PATH")
        cls._orig_worker_path = db._WORKER.get_active_path()
        cls._tmp_db_path = None
        if not cls._orig_env_db:
            # Standalone execution: isolate synthetic rows from repo music_app.db.
            tmp = tempfile.NamedTemporaryFile(prefix="melodify_keyset_", suffix=".db", delete=False)
            tmp.close()
            cls._tmp_db_path = tmp.name
            os.environ["MELODIFY_DB_PATH"] = cls._tmp_db_path
            db.init_db(cls._tmp_db_path)
        else:
            db.init_db()

        # Two pairs share added_at to exercise the video_id tie-break.
        rows = [
            (TAG + "a", ADDED % 1), (TAG + "b", ADDED % 1),
            (TAG + "c", ADDED % 2), (TAG + "d", ADDED % 2),
            (TAG + "e", ADDED % 3),
        ]

        def _seed(conn):
            for vid, added in rows:
                conn.execute(
                    "INSERT OR REPLACE INTO tracks "
                    "(video_id, title, artist, url, duration, artwork, added_at, media_type) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (vid, "Keyset " + vid[-1], "Test", "https://example.invalid/" + vid,
                     60, "", added, "song"),
                )

        db._WORKER.submit_write(_seed, wait=True)
        db.flush_db_writes()

    @classmethod
    def tearDownClass(cls):
        db._WORKER.submit_write(
            lambda conn: conn.execute("DELETE FROM tracks WHERE video_id LIKE ?", (TAG + "%",)),
            wait=True,
        )
        db.flush_db_writes()
        if cls._tmp_db_path:
            db._WORKER.set_db_path(cls._orig_worker_path)
            db._WORKER.reset_connections()
            if cls._orig_env_db is None:
                os.environ.pop("MELODIFY_DB_PATH", None)
            else:
                os.environ["MELODIFY_DB_PATH"] = cls._orig_env_db
            for suffix in ("", "-wal", "-shm"):
                try:
                    os.remove(cls._tmp_db_path + suffix)
                except OSError:
                    pass

    def test_index_exists(self):
        conn = db.get_connection()
        names = {
            r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }
        self.assertIn("idx_tracks_added_at_vid", names)

    def test_pages_are_stable_and_complete(self):
        seen = []
        cursor = {}
        for _ in range(200):
            page = db.get_tracks_page(
                limit=2,
                before_added_at=cursor.get("added_at"),
                before_video_id=cursor.get("video_id"),
            )
            items = page["items"]
            if not items:
                break
            seen.extend(str(i["video_id"]) for i in items)
            cursor = page["next_cursor"]
            if cursor is None:
                break
        ours = [v for v in seen if v.startswith(TAG)]
        self.assertEqual(len(ours), 5, f"expected all 5 tagged tracks, got {ours}")
        self.assertEqual(len(set(ours)), 5, "keyset pages must not duplicate rows")
        self.assertEqual(len(seen), len(set(seen)), "no duplicates across the whole walk")

    def test_order_is_added_at_desc_then_video_id_desc(self):
        page = db.get_tracks_page(limit=500)
        keys = [(str(i.get("added_at")), str(i["video_id"])) for i in page["items"]]
        self.assertEqual(keys, sorted(keys, reverse=True))

    def test_page_size_cap(self):
        page = db.get_tracks_page(limit=9999)
        self.assertLessEqual(len(page["items"]), 500)


if __name__ == "__main__":
    unittest.main(verbosity=2)
