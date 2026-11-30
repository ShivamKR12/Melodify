# Feature Status — four-state contract

Statuses are deliberately distinct:

- **Implemented** — code exists in the inspected source.
- **Verified** — a test against that exact code path passed (tier noted).
- **Partially verified** — some scenarios tested, others not.
- **Planned** — designed but not implemented.

## Core application

| Feature | Status | Evidence / tier |
|---|---|---|
| Unified activity/trace/metric telemetry + LAN export | Implemented + Verified (headless) | `services/activity_telemetry.py`, `services/telemetry_http.py`, `tests/test_activity_telemetry.py` — events, trace parent links, redaction, JSONL/ZIP export and all 5 HTTP endpoints pass |
| Delegating `MusicApp` shell + 11 coordinators | Implemented + Verified | `tests/test_app_coordinators.py` (headless), main.py ~530 lines |
| Playback state machine, queue, repeat/shuffle | Implemented + Partially verified | `controllers/player_controller.py`; headless queue tests; Android media buttons mocked only |
| Optimistic favorite with async SQLite + rollback | Implemented + Verified | player_controller, DB worker suite (headless) |
| WAL single-writer database worker, FK, Unicode sanitation | Implemented + Verified | `models/db_worker.py`, `test_db_worker_wal_fk_unicode.py` (headless, real SQLite) |
| `TrackModel` serialization | Implemented + Verified | unit tests in `test_podcasts_and_trending.py` |
| Application lifecycle / session restore | Implemented + Partially verified | `app_core/lifecycle.py`; mocked JNI tests; not device-proven |

## Audio and streaming

| Feature | Status | Evidence / tier |
|---|---|---|
| Desktop PCM pipeline (decode → DSP → SDL2/null output) | Implemented + Verified | `test_audio_dsp_pipeline.py` (desktop real WAV/MP3/Opus/M4A + SDL2 device) |
| 10-band RBJ EQ, reverb, limiter, dual-deck crossfade | Implemented + Verified | DSP unit/integration tests; DSP CPU 0.44–1.43% in headless telemetry |
| Lazy SciPy with NumPy fallback | Implemented + Verified | `services/dsp_pipeline.py`; startup benchmark; CPU telemetry |
| Progressive buffering with atomic promotion | Implemented + Partially verified | `test_youtube_buffering_and_progressive_streaming.py` with local HTTP server (headless); no unstable-network device test |
| YouTube extraction resilience (tiers, PO-token hook, retries, redaction) | Implemented + Partially verified | `test_youtube_extraction_resilience.py` (headless + live metadata probes); no PO-token provider on device |
| JioSaavn 320 kbps resolution / DES | Implemented + Verified | `test_multi_source_providers.py` with live provider |
| Spotify metadata/playlist import | Implemented + Verified | same suite; explicitly **not** audio playback |
| SponsorBlock segment skipping | Implemented + Partially verified | unit tests; no on-device segment test |
| AutoEq headphone profiles | Implemented + Partially verified | profile table + desktop DSP path; Android uses `android.media.audiofx` |

## Network / recommendations

| Feature | Status | Evidence / tier |
|---|---|---|
| Multi-provider router and search | Implemented + Verified | live provider suite (real network) |
| Dynamic recommendation engine and scoring math | Implemented + Verified | 13/13 math/boundary tests |
| AI/tutorial/compilation content gate | Implemented + Partially verified | unit + DB read probes; "All Sources" search results filtered; device UI not yet checked |

## UI and interaction

| Feature | Status | Evidence / tier |
|---|---|---|
| Lazy screen manager, 21 screens | Implemented + Verified | benchmark + geometry suites |
| Material 3 theme, dynamic palette from artwork | Implemented + Verified | `test_simpmusic_color_palette.py` (headless) |
| Full-screen synchronized lyrics | Implemented + Partially verified | lyrics math + screen suite; Hindi glyph/sync device check pending |
| Search pill, inline clear, debounced suggestions | Implemented + **Verified on device (v0.1.10)** | Screenshot `v0110_search.png` shows uniform pill; square-corner fill gone |
| Tab crossfade, swipe-to-like/queue, haptics, icon pop | Implemented + Partially verified | parity suite + regression suite; device haptics/frame pacing not measured |
| Precise scroll, state-layer reset, FAB touch containment | Implemented + Partially verified | regression suite; device feel/touch re-test pending |
| Library rows + collection cards | Partially verified | Device sweep showed chips/FAB work but Favorites/Artists/Most Played/Downloaded cards and song rows did not open/play on v0.1.11. Generic screen-level tap fallback in `views/screens.py` (v0.1.15) awaiting device verification |
| Default music-note artwork | Implemented (asset present) | uncommitted user asset was included in v0.1.9; visual check pending |

## Android platform

| Feature | Status | Evidence / tier |
|---|---|---|
| MediaStyle notification, Now Bar, MediaSession bridge (Java + Python) | Implemented + Partially verified | mocked JNI suite; `foreground_service_active=false` in last device probe |
| Audio focus / noisy / Bluetooth routing | Implemented + Partially verified | mocked JNI suite only |
| Scoped storage / MediaStore | Implemented + Partially verified | mocked ContentResolver suite; 2 music files on device |
| Foreground service runtime behaviour | Planned / partially implemented | manifest + `service/main.py` exist; not proven active in a device run |
| Perfetto trace, on-device frame pacing, battery telemetry | Planned | no trace captured |

## Known incomplete / planned

- Full device verification of v0.1.9 (phone disconnected at package creation).
- Perfetto / Android Studio Profiler traces for stutter, memory, and energy.
- Unstable-network, background playback, incoming-call and Bluetooth scenario suites.
- CJK/Cyrillic font fallback beyond the bundled Devanagari+Latin face.
- Benchmark harness for callback-to-paint interaction latency (`UI_UX_LATENCY_TARGETS_PLAN.md` §5).
- Fully optimistic `play_selected_track()` (remaining synchronous model/queue work).
