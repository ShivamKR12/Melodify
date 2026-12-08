# CI Fix Plan: Artist Profile SQLite Lookup & Pytest Keyset DB Isolation

- **Status:** Implemented (Headless targeted verification pending CI)
- **Why:**
  1. `tests/test_battery_fixes.py` Test 10 failed on GitHub Actions (`50/51`) because commit `1401b96` seeded `"MC Square"` into SQLite, while `CatalogCoordinator.open_artist()` only searched in-memory `offline_tracks` and `playlist_model.tracks`.
  2. `tests/test_keyset_pagination.py` failed the Linux `pytest tests/` baseline intermittently (`database disk image is malformed` in `test_simpmusic_features_and_dynamic_playlists.py`) because it overwrote `MELODIFY_DB_PATH` at module import time and called `os.remove(_TMP_DB_PATH)` in `tearDownClass()` without flushing/resetting `db._WORKER`, leaving an unlinked DB inode + stale `-wal`/`-shm` sidecars.
- **Files Changed:**
  - `app_core/catalog_coordinator.py` (`open_artist`): also read matching SQLite tracks via `get_all_tracks(media_type="song")` / `TrackModel.from_dict()`, deduplicated by `video_id`.
  - `tests/test_keyset_pagination.py`: respect pre-configured `MELODIFY_DB_PATH` under `conftest.py` / `run_all_tests.py`; when standalone, create temp DB in `setUpClass` and flush/reset `_WORKER` connections + restore `MELODIFY_DB_PATH` + remove `.db`/`-wal`/`-shm` in `tearDownClass`.
  - `tests/test_app_coordinators.py`: unit test covering `CatalogCoordinator.open_artist` SQLite track inclusion and `video_id` deduplication.
- **Risks & Rollback:** Minimal localized changes; revertible via single commit.
- **Verification Scope:**
  - **Unit / Integration (Headless local):** `ruff check` + targeted `tests/test_battery_fixes.py`, `tests/test_keyset_pagination.py`, `tests/test_app_coordinators.py`, `tests/test_artist_and_album_dynamic.py`.
  - **Full CI (`ubuntu-22.04`):** `Melodify Automated Test CI` + `Mutation: services (Audio & Media)` after push.
  - **Device testing:** Not performed (headless CI / DB & coordinator test isolation fix).
