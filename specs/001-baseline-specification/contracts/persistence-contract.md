# Contract: Persistence (SQLite WAL + DatabaseWorker)

**Feature**: `001-baseline-specification` | **Date**: 2026-12-12

## Authority

`models/database.py` + `models/db_worker.py::DatabaseWorker` (DEC-006).

## Invariants (NON-NEGOTIABLE)

1. **Connection setup** for every connection: WAL mode, `PRAGMA foreign_keys = ON`,
   `synchronous = NORMAL`, `busy_timeout = 5000` (`configure_connection`).
2. **Single writer**: ALL writes (inserts/updates/deletes) go through the `DatabaseWorker`
   daemon-thread queue. Never open a write transaction on a UI/worker thread outside it.
3. **UI-thread reads** must use the async helpers (`submit_read` queue + callback), e.g.
   `get_recently_played_async`, `get_recently_added_async`, `get_playlist_tracks_async`,
   `get_active_playlist_tracks_async`, `get_library_analytics_summary_async`,
   `get_heavy_rotation_async`. Synchronous reads on the UI thread were the root cause of
   130–250 ms cold-build stalls (OI-031) and a 2.4 s playlist stall (OI-032).
4. **Optimistic write-through**: UI threads update in-memory caches synchronously, then enqueue
   the write; the cache is the read source of truth for that screen until the DB confirms.
5. **Text sanitation**: all text written through the worker passes `DatabaseWorker.sanitize_text()`
   (Unicode-safe, strips control chars).
6. **Numeric guards**: every numeric cast from scraped/DB metadata uses `_safe_int` — bare
   `int(...)` is prohibited (FR-024). `is_podcast_item` and `TrackModel.from_dict` are the
   canonical guarded paths.
7. **Path isolation**: `get_db_path()` honors `MELODIFY_DB_PATH` (CI isolation); Android resolves
   `user_data_dir`; foreign-OS local paths are pruned (`is_foreign_os_local_path`, OI-020).
8. **Pagination**: large list reads use keyset pagination
   `get_tracks_page(limit, before_added_at, before_video_id)` on the
   `(added_at DESC, video_id DESC)` index — no `OFFSET` (OI-004 part 3).

## Write Path (sequence)

```text
UI thread                         DatabaseWorker (daemon)
    |  optimistic cache update        |
    |  enqueue write (queue)          |
    |--------------------------------->|  apply on writer conn (WAL)
    |                                  |  confirm -> callback (Clock.schedule_once)
```

## Verification

- `tests/test_db_worker_wal_fk_unicode.py` — WAL/FK/unicode + single-writer semantics.
- `tests/test_keyset_pagination.py` — pagination parity.
- `tests/test_settings_and_persistence.py` — settings hydration round-trip.
- `tests/test_playlist_async_population.py` — async playlist reads, no network fallback.
