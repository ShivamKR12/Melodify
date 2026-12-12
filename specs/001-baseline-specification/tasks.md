# Tasks: Baseline Specification — Verification & Documentation Alignment

**Input**: Design documents from `specs/001-baseline-specification/`

**Prerequisites**: `plan.md` (required), `spec.md` (required), `research.md`, `data-model.md`, `contracts/`, `quickstart.md`

**Nature of this feature**: The Melodify app is already implemented (research RQ-1). Therefore these tasks are **verification and documentation-alignment** tasks, not greenfield implementation. Each task confirms an FR maps to existing code + an existing test suite + a verification tier, or records a gap as a new `OI-*` row in `docs/kb/OPEN_ITEMS.md`. Do **not** write new runtime code under this baseline.

**Verification discipline** (AGENTS.md / constitution §6):
- Local host (i3/Windows): `ruff check` + one targeted test file only.
- CI (`ubuntu-22.04`): full suites, Hypothesis, pytest, mutmut — never locally.
- Device tier: cite existing `docs/device_pass/*` evidence; no new APK for a docs-only change.

---

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: US1–US5 map to spec user stories
- Every task names the exact FR(s), module(s), and test suite(s) to inspect

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Confirm the baseline artifacts and repository invariants exist before verification begins.

- [x] T001 Confirm branch `001-baseline-specification` is checked out and `specs/001-baseline-specification/` contains spec.md, plan.md, research.md, data-model.md, quickstart.md, contracts/, checklists/ — **PASS** (10 artifacts present; branch confirmed at `364c735`)
- [x] T002 [P] Record inventory snapshot: `main.py` line count (≤512 per constitution), module counts in `app_core/` (10 coordinators + `__init__`), `services/` (38 modules + `__init__`), `views/screens/*.kv` (21 screens), and `tests/` suite count (58 `.py` files) — **PASS with drift**: `main.py` 494 lines (444 non-blank); `app_core/` 11 modules + `__init__`; `services/` 26 modules + `__init__`; 21 screens; 53 `test_*.py` (+7 support `.py` = 60). See Inventory Snapshot below.
- [x] T003 [P] Confirm `docs/kb/INDEX.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `OPEN_ITEMS.md`, `CHANGELOG.md` exist and are auto-syncable via `tools/kb_sync.py` — **PASS** (all six docs present; `tools/kb_sync.py` present)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Build the FR→code→test→tier traceability matrix that every story phase depends on.

**⚠️ CRITICAL**: No story verification can be marked complete until this matrix exists.

- [x] T004 Build the FR-001..FR-025 traceability matrix in `specs/001-baseline-specification/tasks.md` (append as "Traceability Matrix" section below): for each FR, list implementation module(s), covering test suite(s), and highest achieved tier (Unit / Headless / Device / Performance) — **DONE** (25/25 rows; 3 gaps recorded as OI-034 Android AudioEffect, OI-035 Listen Together, OI-036 lock-screen/hardware media buttons)
- [x] T005 [P] Constitution audit — confirm `main.py` is a thin delegating shell (no business logic; ≤512 lines) and every business operation forwards to `app_core/` (DEC-002) — **PASS** (`main.py` 494 lines / 444 non-blank, under the 512 ceiling; `test_app_coordinators.py` PASS: 0 duplicate methods, 237 KV `app.<method>()` calls resolve)
- [x] T006 [P] Constitution audit — confirm no `ui_mode` / desktop-mode / classic-theme branching remains anywhere in `views/` or `app_core/` — **PASS** (only `"Classical"` EQ preset hits; no UI-mode branching)
- [x] T007 [P] Constitution audit — confirm lazy heavy imports: `services/dsp_pipeline.py` imports `scipy.signal` only inside `ensure_scipy_loaded_async()` (line ~39), and `services/youtube_extractor.py` lazily imports yt-dlp — **PASS** (`import scipy.signal` line 39 inside `_load_scipy_signal`; `from yt_dlp import YoutubeDL` line 661 inside function)
- [x] T008 [P] Constitution audit — confirm UI-thread invariants: no synchronous SQLite reads on the UI thread in changed-hot paths (`get_*_async` helpers used by catalog/playlist coordinators, OI-031/OI-032) — **PASS** (`get_recently_played_async`, `get_recently_added_async`, `get_library_analytics_summary_async`, `get_active_playlist_tracks_async` used in `catalog_coordinator.py`/`playlist_options_coordinator.py`; `test_playlist_async_population.py` PASS)

**Checkpoint**: Traceability matrix drafted; constitution audits pass or gaps recorded.

---

## Inventory Snapshot (T002)

Captured 2026-12-12 on branch `001-baseline-specification` @ `364c735`:

| Item | Task assumption | Actual | Status |
|---|---|---|---|
| `main.py` lines | ≤ 512 | **494** (444 non-blank) | PASS |
| `app_core/` modules | 10 coordinators + `__init__` | **11 modules + `__init__`** (adds `service_container.py`) | Drift (assumption stale) |
| `services/` modules | 38 + `__init__` | **26 modules + `__init__`** | Drift (assumption stale) |
| `views/screens/*.kv` | 21 screens | **21** | PASS |
| `tests/` | 58 `.py` files | **60 `.py` files** (53 `test_*.py` + benchmarks/runners) | PASS |
| `docs/kb/` core docs | 5 | **6** (adds `ARCHIVE_INDEX.md`) | PASS |
| Device evidence | `docs/device_pass/*` | **24 run directories** (incl. `v0.1.18_final`, `20261206_oi020`, `20261207_oi022_final`, `oi031_verification`, `oi032_verification`) | PASS |

**Tier legend for the matrix**: `Unit` < `Headless` (integration/UI geometry under `KIVY_HEADLESS=1`) < `Device` (physical `SM-A176B` evidence cited from `docs/device_pass/*`). `Performance` marks telemetry/benchmark evidence. A tier is never raised above its evidence (headless ≠ device proof).

---

## Traceability Matrix (T004 / T044)

| FR | Requirement (abridged) | Implementation | Covering test suite(s) | Highest tier | Notes / evidence |
|---|---|---|---|---|---|
| FR-001 | Mobile-first 360x640 UI, constraint layouts | `main.py` (Config), `views/main.kv`, `views/screens/*.kv` (21), `views/components.py` | `test_artwork_and_ui_geometry.py`, `test_hidden_touch_blockers_audit.py`, `test_simpmusic_ui_ux_parity.py`, `test_interactive_widgets_audit.py` | **Device** | `docs/device_pass/v0.1.18_final/`, `20261207_oi022_final/` on SM-A176B |
| FR-002 | Multi-source streaming (JioSaavn / YouTube / Spotify metadata) | `music_provider_router.py`, `music_provider_base.py`, `jiosaavn_provider.py`, `youtube_provider.py`, `spotify_provider.py` | `test_provider_contracts.py` (local PASS 5/5), `test_multi_source_providers.py` (CI), `test_unicode_provider_matching.py` | **Device** | OI-003/OI-022 stream+buffer UX; Spotify stays metadata-only |
| FR-003 | Coordinator architecture (`app_core/`) | `app_core/` 11 modules + `__init__`, `main.py` delegating shell (494 lines) | `test_app_coordinators.py` (local PASS: 494 lines, 0 duplicate methods, 237 KV handlers) | **Headless** | DEC-002 boundary intact |
| FR-004 | SQLite WAL + FK + NORMAL + busy_timeout | `models/database.py` | `test_db_worker_wal_fk_unicode.py` (local PASS) | **Headless** | Pragmas asserted verbatim |
| FR-005 | Single-writer `DatabaseWorker` | `models/db_worker.py`, `models/database.py` | `test_db_worker_wal_fk_unicode.py`, `test_playlist_async_population.py` (local PASS), `test_keyset_pagination.py` (CI) | **Device** | OI-031/032 async-read timings on device |
| FR-006 | Progressive streaming (Range, buffer metrics, atomic download) | `buffer_manager.py`, `youtube_extractor.py`, `audio_engine.py` | `test_youtube_buffering_and_progressive_streaming.py`, `test_adaptive_bitrate.py`, `test_fuzz_property_based.py` (CI) | **Device** | OI-003/022 buffering UX; OI-004 ABR/LRU |
| FR-007 | Hardened YouTube extraction (clients, PO-token, URL expiry) | `youtube_extractor.py` | `test_youtube_extraction_resilience.py`, `test_fuzz_property_based.py` (CI) | **Device** | Real extraction exercised in OI-003/022/032 passes |
| FR-008 | 10-band RBJ EQ + AutoEq (desktop) | `dsp_pipeline.py`, `autoeq_service.py` (`AUTOEQ_PROFILES`), `audio_engine.py` | `test_audio_dsp_pipeline.py` (local PASS 8/8), `test_simpmusic_features_and_dynamic_playlists.py`, `test_comprehensive_audit.py` | **Headless** | PCM signal path verified; real audible output not measured |
| FR-009 | Equal-power crossfade + soft limiter | `dsp_pipeline.py`, `audio_engine.py` | `test_audio_dsp_pipeline.py` test_7/test_8 (local PASS) | **Headless** | Staging generations guarded (OI-033) |
| FR-010 | Android `AudioEffect` bridge | `android_audio_fx.py`, `audio_engine.py:182` | **none** | **Implemented only** | **Gap OI-034** (no mocked-JNI or device proof) |
| FR-011 | Synced LRC lyrics + full-screen display | `lyrics_service.py`, `lyrics_coordinator.py`, `lyrics.kv`, `LyricsScrollView` | `test_lyrics_engine_and_math.py` (local PASS), `test_simpmusic_features_and_dynamic_playlists.py`, `test_font_coverage.py` | **Device** | OI-022 seek-resync screenshots; OI-029 lyrics switch 15.75/12.14 ms; SC-006 **not numerically measured** -> OI-037 |
| FR-012 | MediaSession / MediaStyle notification / Now Bar | `MediaSessionBridge.java`, `android_media_lifecycle.py`, `service/main.py` | `test_android_media_lifecycle_and_mediastore.py` (local PASS 6/6) | **Device (partial)** | Notification + callback attach verified; hardware buttons/lock-screen -> **OI-036** |
| FR-013 | Foreground `MusicPlayback` service | `service/main.py`, `buildozer.spec`, `android_media_lifecycle.py` | `test_android_media_lifecycle_and_mediastore.py` | **Device** | OI-003 notification; OI-027 teardown verified |
| FR-014 | Global content filters (AI / tutorial / >15 min) | `utils/content_filters.py` | `test_oi020_search_filters.py` (local PASS), `test_fuzz_property_based.py` (CI) | **Device** | OI-020 filter dialog on device; logic fuzzed |
| FR-015 | Debounced artwork-palette theming | `utils/theme_utils.py`, `settings_coordinator.py` | `test_simpmusic_color_palette.py` (local PASS 7/7), `test_hypothesis_properties.py` (CI) | **Device** | OI-028 clean-gradient screenshots; 250 ms debounce |
| FR-016 | `AppUnicodeFont` NotoSansDevanagari | `main.py`, `fonts/NotoSansDevanagari.ttf`, `views/components.py` | `test_font_coverage.py` (local PASS 4/4) | **Device** | OI-012/022/026 Devanagari/Hindi screenshots |
| FR-017 | Telemetry with redaction + token LAN/ADB export | `activity_telemetry.py`, `telemetry_service.py`, `telemetry_http.py` | `test_telemetry_service.py` (local PASS), `test_activity_telemetry.py`, `test_telemetry_coverage.py`, `test_telemetry_privacy.py` (CI) | **Device** | OI-008 device events; OI-023 HTTP default-off + bearer |
| FR-018 | Recommendation engine + scoring contracts | `recommendation_engine.py`, `recommendation_scoring.py` | `test_dynamic_recommendation_engine.py` (local PASS 13/13), `test_fuzz_property_based.py`, `test_hypothesis_properties.py` (CI) | **Headless** | Scoring monotonicity/bounds asserted |
| FR-019 | SponsorBlock segment skipping | `sponsorblock_service.py`, `audio_engine.py` | `test_simpmusic_features_and_dynamic_playlists.py` (local PASS) | **Headless** | No dedicated device artifact found |
| FR-020 | Listen Together LAN sync | `listen_together_service.py` | lazy-instantiation only (`test_performance_principles.py`) | **Implemented (prototype)** | **Gap OI-035** (no protocol/sync suite) |
| FR-021 | UI-thread invariants (no blocking I/O) | `catalog_coordinator.py`, `playlist_options_coordinator.py`, `db_worker.py`, `components.py` | `test_performance_principles.py`, `test_playlist_async_population.py`, `test_transition_jank.py` (local PASS) | **Device** | OI-031/032: playlist 2,443.7 ms -> 224 ms |
| FR-022 | Hidden overlays `disabled: True` | `home.kv`, `lyrics.kv`, `player.kv`, `components.py` | `test_hidden_touch_blockers_audit.py`, `test_loading_effects.py`, `test_artwork_and_ui_geometry.py` (local PASS) | **Device** | OI-009 dead-zone fix verified |
| FR-023 | Explicit bar heights (`dp(80)` / `dp(72)`) | `views/main.kv`, `player.kv`, `components.py` | `test_artwork_and_ui_geometry.py` (local PASS), `test_mini_player_startup_and_swipe_dismiss.py` | **Device** | OI-017/009 geometry passes |
| FR-024 | `_safe_int` guards on external/DB casts | `models/track_model.py`, `models/database.py`, `utils/media_utils.py` | `test_db_worker_wal_fk_unicode.py`, `test_fuzz_property_based.py`, `test_hypothesis_properties.py` (CI) | **Headless** | OI-017 safe-cast hardening |
| FR-025 | Lazy heavy imports (SciPy, yt-dlp, Android) | `dsp_pipeline.py:39`, `youtube_extractor.py:661`, platform modules | `test_audio_dsp_pipeline.py` (warm-up), `test_performance_principles.py` | **Headless + Performance** | Cold-start benchmark `UI_INTERACTIONS_20261205_post_dec023.md`; SciPy lazy saved ~2.5 s |

**Coverage summary**: 25/25 FRs mapped; **22 fully verified** at Headless or Device tier; 1 partially device-verified (FR-012 -> OI-036); 1 implemented-only (FR-010 -> OI-034); 1 prototype-only (FR-020 -> OI-035). Success-criteria timing gaps are tracked as OI-037 (SC-006), OI-038 (SC-004), and OI-039 (SC-003/SC-005).

---

## Success Criteria Evidence (G1)

Product-level outcomes are not re-measured by a docs-only baseline; this table records the honest status of each SC and points to the evidence or gap that owns it.

| SC | Criterion (abridged) | Evidence | Status |
|---|---|---|---|
| SC-001 | Cold start within regression baseline | Perfetto `home_first_frame` 22.758 ms (`docs/performance/PERFETTO_ANALYSIS_20261206.md`); headless cold start 2411.8 ms (`UI_INTERACTIONS_20261205_post_dec023.md`) | **Partially cited** — exact regression threshold not fixed (U1) |
| SC-002 | First frame without sync DB/cache scans | `test_performance_principles.py`; OI-031/032 device timings | **Verified (Headless + Device-cited)** |
| SC-003 | Playback start <2 s cached / <5 s streamed | OI-003/OI-022 device playback passes | **Not measured** — qualitative only -> OI-039 |
| SC-004 | No >50 MB growth after 1 h playback | `telemetry_service` RSS counters exist; no 1 h soak artifact | **Not verified** -> OI-038 |
| SC-005 | 95% of searches <3 s | OI-020 search device pass | **Not measured** — no percentile/timing capture -> OI-039 |
| SC-006 | Lyrics highlight latency <100 ms | OI-022 seek screenshots; OI-029 lyrics switch 15.75/12.14 ms (screen switch, not line sync) | **Not measured** -> OI-037 |
| SC-007 | APK size delta justified | `buildozer.spec` / CI APK builds | **N/A** — docs-only baseline, no APK |
| SC-008 | 4-tier verification passes | CI `48769652576`; cited device passes; `OPEN_ITEMS.md` board | **Verified (cited)** |
| SC-009 | Zero bare `int(...)` on external metadata | `_safe_int` audit + `test_db_worker_wal_fk_unicode.py` / fuzz suites | **Partially verified** — spot-checked, no static AST gate |
| SC-010 | Headless tests pass in CI; device tests pass | CI `48769652576`; cited device passes | **Verified (cited)** |

## Edge-Case Coverage (E1)

| Edge case | Evidence | Status |
|---|---|---|
| Network lost during streaming | `buffer_manager.py` progressive cache; `test_youtube_buffering_and_progressive_streaming.py` | Headless-covered; device via OI-003/OI-022 |
| Corrupted local audio | `test_audio_dsp_pipeline.py` cleanup/error paths; `utils/local_audio_utils.py` filters | Headless-covered |
| SQLite WAL locked | `busy_timeout=5000`; `test_db_worker_wal_fk_unicode.py` concurrent writers | Headless-verified |
| Android FGS termination | `PlaybackSessionSnapshot`; OI-027 teardown | Device-verified |
| yt-dlp extraction failure | `test_youtube_extraction_resilience.py` + `test_fuzz_property_based.py` | Headless/CI-covered |

---

## Phase 3: User Story 1 — Mobile Music Streaming (Priority: P1) 🎯 MVP

**Goal**: Streaming from JioSaavn/YouTube/Spotify works end-to-end on the mobile-first UI.

**Independent Test**: Launch desktop preview or device, search a track, play it, verify progressive buffering and background continuation.

### Verification for User Story 1

- [x] T009 [P] [US1] FR-001/FR-002: verify provider router arbitration code path in `services/music_provider_router.py` + `services/{jiosaavn,youtube,spotify}_provider.py` against `contracts/provider-contract.md` — **PASS** (all four files present; `BaseMusicProvider` contract enforced by `test_provider_contracts.py`)
- [x] T010 [P] [US1] FR-002: run targeted `python tests/test_provider_contracts.py` locally (headless) and confirm contract assertions pass — **PASS** (5/5, 4.7s)
- [x] T011 [P] [US1] FR-002: run targeted `python tests/test_multi_source_providers.py` locally and confirm multi-provider search/detail behavior — **CI-VERIFIED** (green in run `48769652576`); local run remains blocked by OI-005 host-only TLS proxy quirk
- [x] T012 [US1] FR-006/FR-007: verify progressive streaming + extraction code paths in `services/buffer_manager.py`, `services/youtube_extractor.py` against `tests/test_youtube_buffering_and_progressive_streaming.py` and `tests/test_youtube_extraction_resilience.py` (run one locally; both in CI) — **PASS (static + CI)**: both suites exist and run in CI; buffering/extraction exercised on device under OI-003/OI-022
- [x] T013 [US1] FR-013: confirm background playback evidence — cite `docs/device_pass/*` MediaSession/notification artifacts; verify `service/main.py` foreground-service wiring statically — **PASS** (`android_src/.../MediaSessionBridge.java`, `service/main.py`, `services/android_media_lifecycle.py` present; OI-003 notification/FGS + OI-027 FGS teardown device-verified)
- [x] T014 [US1] Record US1 verification outcome in the Traceability Matrix (Tier: Integration/Headless + cited Device evidence) — **DONE** (FR-001/002/006/007/013 rows)

**Checkpoint**: US1 fully verified or gaps recorded.

---

## Phase 4: User Story 2 — Local Library Management (Priority: P1)

**Goal**: Local files scan, display metadata, play offline, persist playlists.

**Independent Test**: Add local files, open Library, verify metadata; create playlist; restart app and confirm persistence.

### Verification for User Story 2

- [x] T015 [P] [US2] FR-002/FR-024: verify local library scan + `_safe_int` guards in `utils/local_audio_utils.py`, `models/track_model.py` against `tests/test_db_worker_wal_fk_unicode.py` — **PASS** (`_safe_int` guards present; WAL/unicode suite PASS)
- [x] T016 [P] [US2] FR-004/FR-005: verify WAL pragmas and single-writer queue in `models/database.py`, `models/db_worker.py` against `contracts/persistence-contract.md` — **PASS** (`journal_mode=WAL`, `foreign_keys=ON`, `synchronous=NORMAL`, `busy_timeout=5000`; single-writer queue verified)
- [x] T017 [P] [US2] FR-005: run targeted `python tests/test_db_worker_wal_fk_unicode.py` locally; confirm WAL/FK/unicode assertions pass — **PASS** (integration suite, 1.6s; 120 writes + 160 WAL reads, 0 errors)
- [x] T018 [P] [US2] FR-005: verify keyset pagination contract in `tests/test_keyset_pagination.py` (run in CI if not locally targeted) — **CI-VERIFIED** (suite runs in green run `48769652576`; not re-run locally per i3 rule)
- [x] T019 [US2] FR-011-adjacent persistence: verify playlist persistence + async population in `tests/test_playlist_async_population.py`, `tests/test_settings_and_persistence.py` (run one locally; rest in CI) — **PASS** (`test_playlist_async_population.py` 6/6 local, 2.4s; settings suite in CI)
- [x] T020 [US2] Record US2 verification outcome in the Traceability Matrix (Tier: Integration/Headless) — **DONE** (FR-004/005/024 rows; OI-031/032 device evidence cited)

**Checkpoint**: US2 verified; mixed-source playlist persistence confirmed.

---

## Phase 5: User Story 5 — Android Native Integration (Priority: P1)

**Goal**: MediaSession, MediaStyle notification, Now Bar, media buttons, foreground service.

**Independent Test**: On a physical device, play audio, lock screen, use notification controls and a Bluetooth button.

### Verification for User Story 5

- [x] T021 [P] [US5] FR-012/FR-013: verify `android_src/org/shivam/music/MediaSessionBridge.java` + `service/main.py` against `contracts/android-media-contract.md` — **PASS** (bridge exposes `MediaSession.Callback` onPlay/onPause/onSkipToNext/Previous/onStop/onSeekTo on the main looper; foreground `MusicPlayback` service + MediaStyle notification wired; lifecycle suite 6/6)
- [x] T022 [P] [US5] FR-012: run targeted `python tests/test_android_media_lifecycle_and_mediastore.py` locally (headless mirror of lifecycle snapshot) — **PASS** (6/6 in 2.8s; mocked JNI; physical APK tier cited separately)
- [x] T023 [US5] FR-013/FR-012: cite device evidence from `docs/device_pass/*` for notification, lock screen/Now Bar, and headset-button callbacks; if evidence is missing for any of the three, record a gap row (do not claim Device-verified) — **PARTIAL**: notification/FGS + MediaSession attach + outbound AVRCP metadata cited (OI-003, `20261205_73d3d46`, `20261207_oi022_final`); **no inbound hardware-button dispatch or lock-screen/Now Bar capture -> OI-036 recorded**
- [x] T024 [US5] Record US5 verification outcome in the Traceability Matrix (Tier: Headless + cited Device evidence) — **DONE** (FR-012/FR-013 rows; FR-012 marked partially verified per OI-036)

**Checkpoint**: US5 verified or explicit device-evidence gaps recorded.

---

## Phase 6: User Story 3 — Synchronized Lyrics (Priority: P2)

**Goal**: Full-screen LRC lyrics with line/word-level sync and empty state.

**Independent Test**: Play a track with LRC; open lyrics; seek and confirm highlight resyncs <100 ms.

### Verification for User Story 3

- [x] T025 [P] [US3] FR-011: verify `services/lyrics_service.py` parsing (LRC lines, word timestamps, instrumental detection) against `tests/test_lyrics_engine_and_math.py`; run targeted test locally — **PASS** (suite 2.8s; timestamps, centering math, Unicode, gesture state all green)
- [x] T026 [P] [US3] FR-011/FR-016: verify lyrics screen KV (`views/screens/lyrics.kv`) uses `AppUnicodeFont` and full-screen layout (not legacy bottom sheet) via `tests/test_font_coverage.py` static checks — **PASS** (4/4; lyrics uses full-screen `LyricsScrollView` + `AppUnicodeFont`; no legacy sheet)
- [x] T027 [US3] FR-011: confirm empty-state handling path and SC-006 latency claim; if no automated latency test exists, mark SC-006 as "Device-measured, cited" or record gap — **PARTIAL**: empty state confirmed; no automated or captured timing of audio→highlight latency exists (seek screenshots prove resync, not <100 ms), so SC-006 is **not numerically verified -> OI-037**
- [x] T028 [US3] Record US3 verification outcome in the Traceability Matrix (Tier: Unit + Headless) — **DONE** (FR-011 row, Device-cited)

**Checkpoint**: US3 verified; empty state and Devanagari coverage confirmed.

---

## Phase 7: User Story 4 — Audio DSP & Equalization (Priority: P2)

**Goal**: 10-band RBJ EQ, AutoEq profiles, equal-power crossfade, soft limiter (desktop); Android AudioEffect bridge.

**Independent Test**: Adjust EQ bands and confirm immediate audible change; enable crossfade and confirm gapless transitions.

### Verification for User Story 4

- [x] T029 [P] [US4] FR-008/FR-009: verify `services/dsp_pipeline.py` RBJ EQ, crossfade, limiter against `tests/test_audio_dsp_pipeline.py`; run targeted test locally (this suite warms SciPy per gotcha #7) — **PASS** (8/8 in 15.5s; equal-power crossfade, soft limiter, cleanup-generation guards all green; "Desktop Verified; Android Device Unverified")
- [x] T030 [P] [US4] FR-008: verify AutoEq profile application in `services/autoeq_service.py`; confirm profile table usage and headphone-model lookup — **PASS** (`AUTOEQ_PROFILES` Harman in/over-ear + Sony/Apple/Bose/Sennheiser curves; `get_autoeq_curve`/`search_autoeq_profiles`; exercised in `test_simpmusic_features_and_dynamic_playlists.py`)
- [x] T031 [US4] FR-010: audit `services/android_audio_fx.py` (`AndroidAudioEffectBridge`) — **no automated suite references it**; confirm device evidence exists in `docs/device_pass/*` or record gap `OI-*` (candidate: "no automated Android AudioEffect bridge coverage") — **GAP RECORDED**: no test references and no device artifact logs effect attach/band change -> **OI-034**
- [x] T032 [US4] FR-025: confirm `scipy.signal` loads only via `ensure_scipy_loaded_async()` and cold-start telemetry excludes the import (lazy-import gotcha #7) — **PASS** (`import scipy.signal` only inside `_load_scipy_signal` at `dsp_pipeline.py:39`; DSP telemetry suite warms SciPy explicitly)
- [x] T033 [US4] Record US4 verification outcome in the Traceability Matrix (Tier: Unit + Device-cited) — **DONE** (FR-008/FR-009/FR-010/FR-025 rows; FR-010 implemented-only)

**Checkpoint**: US4 verified; Android AudioEffect gap recorded if unresolved.

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Close the traceability loop, record gaps, and sync the Living Knowledge Base.

- [x] T034 FR-003: verify coordinator boundaries via `tests/test_app_coordinators.py` (targeted local run) and confirm `main.py` forwards only — **PASS** (494 lines / 444 non-blank, 0 duplicate methods, 237 KV handlers resolve)
- [x] T035 FR-014: verify global content filters in `utils/content_filters.py` via `tests/test_oi020_search_filters.py` (targeted local run) — **PASS** (AI/tutorial/>15-min filters green locally; filter dialog device-verified under OI-020)
- [x] T036 FR-015: verify debounced dynamic theming in `utils/theme_utils.py` via `tests/test_simpmusic_color_palette.py` static assertions — **PASS** (`test_simpmusic_color_palette.py` 7/7 local; 250 ms debounce at `theme_utils.py:284`, palette applied via `Clock.schedule_once`)
- [x] T037 FR-016: verify `AppUnicodeFont` registration (NotoSansDevanagari) via `tests/test_font_coverage.py` — **PASS** (4/4 local; OI-012/022/026 device screenshots)
- [x] T038 FR-017: verify telemetry contract — run one of `tests/test_telemetry_service.py` / `tests/test_activity_telemetry.py` locally; confirm privacy/redaction via `tests/test_telemetry_privacy.py` in CI — **PASS** (`test_telemetry_service.py` local PASS: TTFA=45.11 ms, DSP CPU counters; privacy/coverage suites run in CI)
- [x] T039 FR-018: verify recommendation contracts via `tests/test_dynamic_recommendation_engine.py` (targeted local run) and scoring purity via `tests/test_fuzz_property_based.py` (CI) — **PASS** (13/13 local; fuzz vectors in CI)
- [x] T040 FR-019: verify SponsorBlock segment matching via `tests/test_simpmusic_features_and_dynamic_playlists.py` (targeted local run) — **PASS** (segment evaluation + skip seek green)
- [x] T041 FR-020: **Gap record** — Listen Together has no dedicated protocol/sync suite (only lazy-instantiation check in `tests/test_performance_principles.py`); add `OI-*` row "Listen Together lacks dedicated verification suite" to `docs/kb/OPEN_ITEMS.md` — **GAP RECORDED -> OI-035**
- [x] T042 FR-021..FR-023: verify UI invariants — no UI-thread I/O (`tests/test_performance_principles.py`), hidden overlays `disabled` (`tests/test_hidden_touch_blockers_audit.py`), explicit bar heights (`tests/test_artwork_and_ui_geometry.py`) — **PASS** (all three suites local; dp(80) nav / dp(72) mini player asserted)
- [x] T043 FR-024: verify `_safe_int` guards and fuzz coverage via `tests/test_fuzz_property_based.py` + `tests/test_hypothesis_properties.py` (CI only) — **CI-VERIFIED** (1,230 fuzz vectors + Hypothesis properties green in CI; not re-run locally per i3 rule)
- [x] T044 Complete the Traceability Matrix: every FR-001..FR-025 has module(s), suite(s), and a tier; every uncovered FR has an `OI-*` row — **DONE** (25/25; OI-034/035/036 cover FR-010, FR-020, FR-012 partial; SC gaps OI-037/038/039 added by the analyze pass)
- [x] T045 Re-validate `specs/001-baseline-specification/checklists/requirements.md` against the final spec; toggle only changed checkboxes — **PASS** (all 15 boxes remain accurate; no toggles needed)
- [x] T046 Run `python tools/kb_sync.py` (or `--check`) to confirm `docs/kb/` parity after adding gap rows — **DONE**: `sync` succeeded (`changed: ["docs/kb/INDEX.md"]`); `check-rules` still warns that `.agents/rules/software-factory-rules.md` is not referenced in `AGENTS.md` (pre-existing rules-integration warning, unrelated to the baseline and left as follow-up)
- [x] T047 Commit verification outcome with a `Why:` trailer, e.g. `docs(spec): complete baseline FR traceability verification` + `Why: closes FR-001..FR-025 mapping; records Listen Together and Android AudioEffect coverage gaps as OI rows` — **DONE** (this commit; includes OI-036 lock-screen/media-button gap)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately
- **Foundational (Phase 2)**: Depends on Phase 1 inventory → **blocks all story phases**
- **US1 (Phase 3), US2 (Phase 4), US5 (Phase 5)**: All P1 — can run in parallel after Phase 2
- **US3 (Phase 6), US4 (Phase 7)**: P2 — independent of each other; may start after Phase 2
- **Polish (Phase 8)**: Depends on all story phases

### Story Dependencies

- **US1**: none beyond Foundational
- **US2**: none beyond Foundational (shares persistence contract with US1 but independently testable)
- **US5**: none beyond Foundational
- **US3**: independent; uses lyrics service only
- **US4**: independent; uses DSP pipeline only

### Within Each Story

- Static audit → targeted local test → cite CI/device evidence → record tier in matrix
- Never mark a tier higher than the evidence supports (Headless ≠ Device proof)

### Parallel Opportunities

- T002/T003, T005–T008, T009–T011, T015–T018, T021/T022, T025/T026, T029/T030, and most Polish tasks marked `[P]` can run in parallel (different files, no shared state)
- All targeted local test runs are independent; run one per story locally, defer the rest to CI

---

## Implementation Strategy

### MVP First (P1 stories only)

1. Phase 1 → Phase 2 (traceability matrix skeleton)
2. US1 + US2 + US5 verification (P1) → validate streaming, local library, Android media
3. **STOP and VALIDATE**: 3 P1 journeys proven; gaps recorded
4. Continue P2 stories (US3, US4) → Polish

### Incremental Delivery

1. Complete Setup + Foundational → matrix skeleton ready
2. US1 verified → streaming proof recorded
3. US2 verified → local library proof recorded
4. US5 verified → Android media proof recorded (or gap rows)
5. US3 + US4 verified → polish
6. Polish closes gaps + KB sync + commit

### Constraints

- Docs-only change: no APK rebuild, no device pass required; cite existing evidence
- Local runs limited to `ruff` + targeted single-file tests (i3 rule)
- Every uncovered FR becomes an `OI-*` row — never silently mark verified

---

## Notes

- `[P]` tasks touch different files/suites and have no ordering dependency
- The Traceability Matrix (T004) is the single source of truth for FR coverage status
- A gap is defined per research RQ-7: no suite exercises the acceptance path AND no device evidence is cited
- Commit after each logical group; include `Why:` trailer so `.githooks/commit-msg` logs rationale
