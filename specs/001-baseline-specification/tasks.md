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

- [ ] T001 Confirm branch `001-baseline-specification` is checked out and `specs/001-baseline-specification/` contains spec.md, plan.md, research.md, data-model.md, quickstart.md, contracts/, checklists/
- [ ] T002 [P] Record inventory snapshot: `main.py` line count (≤512 per constitution), module counts in `app_core/` (10 coordinators + `__init__`), `services/` (38 modules + `__init__`), `views/screens/*.kv` (21 screens), and `tests/` suite count (58 `.py` files)
- [ ] T003 [P] Confirm `docs/kb/INDEX.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `OPEN_ITEMS.md`, `CHANGELOG.md` exist and are auto-syncable via `tools/kb_sync.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Build the FR→code→test→tier traceability matrix that every story phase depends on.

**⚠️ CRITICAL**: No story verification can be marked complete until this matrix exists.

- [ ] T004 Build the FR-001..FR-025 traceability matrix in `specs/001-baseline-specification/tasks.md` (append as "Traceability Matrix" section below): for each FR, list implementation module(s), covering test suite(s), and highest achieved tier (Unit / Headless / Device / Performance)
- [ ] T005 [P] Constitution audit — confirm `main.py` is a thin delegating shell (no business logic; ≤512 lines) and every business operation forwards to `app_core/` (DEC-002)
- [ ] T006 [P] Constitution audit — confirm no `ui_mode` / desktop-mode / classic-theme branching remains anywhere in `views/` or `app_core/`
- [ ] T007 [P] Constitution audit — confirm lazy heavy imports: `services/dsp_pipeline.py` imports `scipy.signal` only inside `ensure_scipy_loaded_async()` (line ~39), and `services/youtube_extractor.py` lazily imports yt-dlp
- [ ] T008 [P] Constitution audit — confirm UI-thread invariants: no synchronous SQLite reads on the UI thread in changed-hot paths (`get_*_async` helpers used by catalog/playlist coordinators, OI-031/OI-032)

**Checkpoint**: Traceability matrix drafted; constitution audits pass or gaps recorded.

---

## Phase 3: User Story 1 — Mobile Music Streaming (Priority: P1) 🎯 MVP

**Goal**: Streaming from JioSaavn/YouTube/Spotify works end-to-end on the mobile-first UI.

**Independent Test**: Launch desktop preview or device, search a track, play it, verify progressive buffering and background continuation.

### Verification for User Story 1

- [ ] T009 [P] [US1] FR-001/FR-002: verify provider router arbitration code path in `services/music_provider_router.py` + `services/{jiosaavn,youtube,spotify}_provider.py` against `contracts/provider-contract.md`
- [ ] T010 [P] [US1] FR-002: run targeted `python tests/test_provider_contracts.py` locally (headless) and confirm contract assertions pass
- [ ] T011 [P] [US1] FR-002: run targeted `python tests/test_multi_source_providers.py` locally and confirm multi-provider search/detail behavior
- [ ] T012 [US1] FR-006/FR-007: verify progressive streaming + extraction code paths in `services/buffer_manager.py`, `services/youtube_extractor.py` against `tests/test_youtube_buffering_and_progressive_streaming.py` and `tests/test_youtube_extraction_resilience.py` (run one locally; both in CI)
- [ ] T013 [US1] FR-013: confirm background playback evidence — cite `docs/device_pass/*` MediaSession/notification artifacts; verify `service/main.py` foreground-service wiring statically
- [ ] T014 [US1] Record US1 verification outcome in the Traceability Matrix (Tier: Integration/Headless + cited Device evidence)

**Checkpoint**: US1 fully verified or gaps recorded.

---

## Phase 4: User Story 2 — Local Library Management (Priority: P1)

**Goal**: Local files scan, display metadata, play offline, persist playlists.

**Independent Test**: Add local files, open Library, verify metadata; create playlist; restart app and confirm persistence.

### Verification for User Story 2

- [ ] T015 [P] [US2] FR-002/FR-024: verify local library scan + `_safe_int` guards in `utils/local_audio_utils.py`, `models/track_model.py` against `tests/test_db_worker_wal_fk_unicode.py`
- [ ] T016 [P] [US2] FR-004/FR-005: verify WAL pragmas and single-writer queue in `models/database.py`, `models/db_worker.py` against `contracts/persistence-contract.md`
- [ ] T017 [P] [US2] FR-005: run targeted `python tests/test_db_worker_wal_fk_unicode.py` locally; confirm WAL/FK/unicode assertions pass
- [ ] T018 [P] [US2] FR-005: verify keyset pagination contract in `tests/test_keyset_pagination.py` (run in CI if not locally targeted)
- [ ] T019 [US2] FR-011-adjacent persistence: verify playlist persistence + async population in `tests/test_playlist_async_population.py`, `tests/test_settings_and_persistence.py` (run one locally; rest in CI)
- [ ] T020 [US2] Record US2 verification outcome in the Traceability Matrix (Tier: Integration/Headless)

**Checkpoint**: US2 verified; mixed-source playlist persistence confirmed.

---

## Phase 5: User Story 5 — Android Native Integration (Priority: P1)

**Goal**: MediaSession, MediaStyle notification, Now Bar, media buttons, foreground service.

**Independent Test**: On a physical device, play audio, lock screen, use notification controls and a Bluetooth button.

### Verification for User Story 5

- [ ] T021 [P] [US5] FR-012/FR-013: verify `android_src/org/shivam/music/MediaSessionBridge.java` + `service/main.py` against `contracts/android-media-contract.md`
- [ ] T022 [P] [US5] FR-012: run targeted `python tests/test_android_media_lifecycle_and_mediastore.py` locally (headless mirror of lifecycle snapshot)
- [ ] T023 [US5] FR-013/FR-012: cite device evidence from `docs/device_pass/*` for notification, lock screen/Now Bar, and headset-button callbacks; if evidence is missing for any of the three, record a gap row (do not claim Device-verified)
- [ ] T024 [US5] Record US5 verification outcome in the Traceability Matrix (Tier: Headless + cited Device evidence)

**Checkpoint**: US5 verified or explicit device-evidence gaps recorded.

---

## Phase 6: User Story 3 — Synchronized Lyrics (Priority: P2)

**Goal**: Full-screen LRC lyrics with line/word-level sync and empty state.

**Independent Test**: Play a track with LRC; open lyrics; seek and confirm highlight resyncs <100 ms.

### Verification for User Story 3

- [ ] T025 [P] [US3] FR-011: verify `services/lyrics_service.py` parsing (LRC lines, word timestamps, instrumental detection) against `tests/test_lyrics_engine_and_math.py`; run targeted test locally
- [ ] T026 [P] [US3] FR-011/FR-016: verify lyrics screen KV (`views/screens/lyrics.kv`) uses `AppUnicodeFont` and full-screen layout (not legacy bottom sheet) via `tests/test_font_coverage.py` static checks
- [ ] T027 [US3] FR-011: confirm empty-state handling path and SC-006 latency claim; if no automated latency test exists, mark SC-006 as "Device-measured, cited" or record gap
- [ ] T028 [US3] Record US3 verification outcome in the Traceability Matrix (Tier: Unit + Headless)

**Checkpoint**: US3 verified; empty state and Devanagari coverage confirmed.

---

## Phase 7: User Story 4 — Audio DSP & Equalization (Priority: P2)

**Goal**: 10-band RBJ EQ, AutoEq profiles, equal-power crossfade, soft limiter (desktop); Android AudioEffect bridge.

**Independent Test**: Adjust EQ bands and confirm immediate audible change; enable crossfade and confirm gapless transitions.

### Verification for User Story 4

- [ ] T029 [P] [US4] FR-008/FR-009: verify `services/dsp_pipeline.py` RBJ EQ, crossfade, limiter against `tests/test_audio_dsp_pipeline.py`; run targeted test locally (this suite warms SciPy per gotcha #7)
- [ ] T030 [P] [US4] FR-008: verify AutoEq profile application in `services/autoeq_service.py`; confirm profile table usage and headphone-model lookup
- [ ] T031 [US4] FR-010: audit `services/android_audio_fx.py` (`AndroidAudioEffectBridge`) — **no automated suite references it**; confirm device evidence exists in `docs/device_pass/*` or record gap `OI-*` (candidate: "no automated Android AudioEffect bridge coverage")
- [ ] T032 [US4] FR-025: confirm `scipy.signal` loads only via `ensure_scipy_loaded_async()` and cold-start telemetry excludes the import (lazy-import gotcha #7)
- [ ] T033 [US4] Record US4 verification outcome in the Traceability Matrix (Tier: Unit + Device-cited)

**Checkpoint**: US4 verified; Android AudioEffect gap recorded if unresolved.

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Close the traceability loop, record gaps, and sync the Living Knowledge Base.

- [ ] T034 FR-003: verify coordinator boundaries via `tests/test_app_coordinators.py` (targeted local run) and confirm `main.py` forwards only
- [ ] T035 FR-014: verify global content filters in `utils/content_filters.py` via `tests/test_oi020_search_filters.py` (targeted local run)
- [ ] T036 FR-015: verify debounced dynamic theming in `utils/theme_utils.py` via `tests/test_simpmusic_color_palette.py` static assertions
- [ ] T037 FR-016: verify `AppUnicodeFont` registration (NotoSansDevanagari) via `tests/test_font_coverage.py`
- [ ] T038 FR-017: verify telemetry contract — run one of `tests/test_telemetry_service.py` / `tests/test_activity_telemetry.py` locally; confirm privacy/redaction via `tests/test_telemetry_privacy.py` in CI
- [ ] T039 FR-018: verify recommendation contracts via `tests/test_dynamic_recommendation_engine.py` (targeted local run) and scoring purity via `tests/test_fuzz_property_based.py` (CI)
- [ ] T040 FR-019: verify SponsorBlock segment matching via `tests/test_simpmusic_features_and_dynamic_playlists.py` (targeted local run)
- [ ] T041 FR-020: **Gap record** — Listen Together has no dedicated protocol/sync suite (only lazy-instantiation check in `tests/test_performance_principles.py`); add `OI-*` row "Listen Together lacks dedicated verification suite" to `docs/kb/OPEN_ITEMS.md`
- [ ] T042 FR-021..FR-023: verify UI invariants — no UI-thread I/O (`tests/test_performance_principles.py`), hidden overlays `disabled` (`tests/test_hidden_touch_blockers_audit.py`), explicit bar heights (`tests/test_artwork_and_ui_geometry.py`)
- [ ] T043 FR-024: verify `_safe_int` guards and fuzz coverage via `tests/test_fuzz_property_based.py` + `tests/test_hypothesis_properties.py` (CI only)
- [ ] T044 Complete the Traceability Matrix: every FR-001..FR-025 has module(s), suite(s), and a tier; every uncovered FR has an `OI-*` row
- [ ] T045 Re-validate `specs/001-baseline-specification/checklists/requirements.md` against the final spec; toggle only changed checkboxes
- [ ] T046 Run `python tools/kb_sync.py` (or `--check`) to confirm `docs/kb/` parity after adding gap rows
- [ ] T047 Commit verification outcome with a `Why:` trailer, e.g. `docs(spec): complete baseline FR traceability verification` + `Why: closes FR-001..FR-025 mapping; records Listen Together and Android AudioEffect coverage gaps as OI rows`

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
