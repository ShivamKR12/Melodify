# Data Model: Baseline Specification

**Feature**: `001-baseline-specification` | **Date**: 2026-12-12

Entities below reflect the shipped model (source of truth: `models/track_model.py`,
`models/database.py`, `services/lyrics_service.py`, `services/android_media_lifecycle.py`,
`services/recommendation_scoring.py`, `app_core/state.py`). No schema migration is introduced.

## Entity Relationship Overview

```text
            +-----------+      1..n     +-----------+
            | Playlist  |-------------->|   Track   |<---- n..n ----+
            +-----------+                +-----------+               |
                     |                          |  |  |               |
        contains (ordered)          metadata   |  |  | stream/lyrics |
                                               |  |  v               |
                                      +--------+  |  +------------+  |
                                      |EQProfile|  |  |LyricsData|  |
                                      +---------+  |  +------------+  |
                                                   v  ^
                                              AudioSession  (snapshot of
                                              (persisted)    Track + queue)
            +--------------+
            | UserProfile  | (derived from playback/skip history; recommendation input)
            +--------------+
```

## Track

**Represents**: a playable audio item (streamed or local).
**Source**: `TrackModel` (`models/track_model.py`), persisted in SQLite `tracks` table.

| Field | Type | Notes |
|---|---|---|
| `id` | str (PK) | Stable track identifier (`video_id` for streamed, path-derived for local) |
| `title` | str | Sanitized via `DatabaseWorker.sanitize_text()` |
| `artist` | str | |
| `album` | str | |
| `duration` | int (s) | |
| `artwork` | str | URL or cached path |
| `source` | str | `jiosaavn` \| `youtube` \| `spotify` \| `local` |
| `stream_url` | str | May be signed/expiring (YouTube) — never assumed permanent |
| `is_podcast` | bool | Guarded by `_safe_int`/safe parse in `from_dict()` |
| `added_at` | datetime | Used by keyset pagination `(added_at DESC, video_id DESC)` |

**Validation**:
- All numeric fields parsed with `_safe_int` (never bare `int(...)` on scraped/DB metadata) — FR-024.
- `from_dict()`/`to_dict()` round-trip is required for thread/DB serialization — FR-024, DEC boundary.
- Content filters (`utils/content_filters.py`) exclude AI-generated / tutorial / >15 min compilations on all reads — FR-014.

**State transitions**: `candidate → queued → active (playing/paused) → history`.

## Playlist

**Represents**: ordered, persisted collection of tracks.
**Source**: `PlaylistModel` (`models/track_model.py`), `playlists`/`playlist_tracks` tables; curated dynamic playlists (`Offline Songs`, `On Repeat`, `Heavy Rotation`, `Forgotten Favorites`, `Your Daily Mix`).

| Field | Type | Notes |
|---|---|---|
| `name` | str (PK) | |
| `track_ids` | ordered list | Maintained in `playlist_tracks` with position |
| `is_dynamic` | bool | Dynamic names use recommendation engine fallback only locally (OI-032) |

**Validation**:
- Population is asynchronous (`get_playlist_tracks_async` / `get_active_playlist_tracks_async`); UI paints placeholder first — OI-031/OI-032.
- Spotify import is metadata-only, resolved through the provider router.

## UserProfile (ListenerFeatures)

**Represents**: derived listener model driving recommendations.
**Source**: `ListenerFeatures` (`services/recommendation_scoring.py`), built from `playback_history`.

| Field | Type | Notes |
|---|---|---|
| genre_affinity | mapping | Recency/novelty weighted |
| recent_items | list | Powers `compute_recent_recall()` |
| skip_patterns | mapping | Powers `compute_skip_penalty()` |
| mood/time/location context | struct | From `DynamicRecommendationEngine` |

**Validation**: explicit data contracts; pure functions tested in `tests/test_dynamic_recommendation_engine.py` and `tests/test_fuzz_property_based.py`.

## AudioSession (PlaybackSessionSnapshot)

**Represents**: restorable playback state for Android lifecycle and resume.
**Source**: `PlaybackSessionSnapshot` (`services/android_media_lifecycle.py`), written to service state path.

| Field | Type | Notes |
|---|---|---|
| `queue` | list[track ids] | |
| `position` | int (track index) | |
| `playhead_s` | float | |
| `shuffle` / `repeat_mode` | enum/str | `off` \| `all` \| `one` (OI-023 correctness) |
| `eq_bands` | list[float] ×10 | See EQProfile |
| `crossfade_s`, `volume` | float | |

**Validation**: `to_dict()`/`from_dict()` round-trip; restored by `ApplicationLifecycle.restore_last_session`.

## LyricsData

**Represents**: parsed synchronized lyrics.
**Source**: `parse_lrc()` / `parse_lrc_words()` (`services/lyrics_service.py`).

| Field | Type | Notes |
|---|---|---|
| lines | list[(t_ms, text)] | LRC tags stripped (`strip_lrc_tags`) |
| words | list[(t_ms, word)] | Word-level for highlight; instrumental lines detected (`is_instrumental_lyric_line`) |

**Validation**: sync latency target <100 ms (SC-006); Devanagari + Latin render via `AppUnicodeFont`.

## EQProfile

**Represents**: 10-band parametric EQ + optional AutoEq correction.
**Source**: `DSPPipeline` (`services/dsp_pipeline.py`), profiles in `services/autoeq_service.py`; Android via `AndroidAudioEffectBridge`.

| Field | Type | Notes |
|---|---|---|
| bands[10] | (freq, gain, q) | RBJ parametric |
| autoeq_profile | str \| None | Headphone correction curve |
| limiter | headroom | Soft limiter applied in pipeline |

**Validation**: `scipy.signal` lazy-loaded only (`ensure_scipy_loaded_async`); tested in `tests/test_audio_dsp_pipeline.py`.

## Persistence Invariants (apply to all entities)

- SQLite WAL; `PRAGMA foreign_keys=ON`, `synchronous=NORMAL`, `busy_timeout=5000`.
- All writes through the single-writer `DatabaseWorker` daemon thread; UI uses optimistic write-through caches.
- UI-thread reads via async `submit_read` helpers (OI-031); legacy `DB_LOCK` reads only for legacy helpers.
- Text sanitized on write (`sanitize_text`); numeric casts guarded (`_safe_int`).
