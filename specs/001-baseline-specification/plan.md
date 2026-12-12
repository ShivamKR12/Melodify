# Implementation Plan: Baseline Specification

**Branch**: `001-baseline-specification` | **Date**: 2026-12-12 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-baseline-specification/spec.md`

## Summary

Establish the authoritative baseline specification for the existing Melodify application — a
mobile-first Kivy/KivyMD 2.0 music streaming app with coordinator-based business logic, dedicated
SQLite WAL persistence, multi-provider audio streaming, and native Android media integration.
This baseline codifies what the app already does so future Spec Kit features can be written as
deltas against it, and every plan/task can be checked against the project constitution.

Because the application is already implemented, this feature's "implementation" is **verification
and documentation alignment**, not greenfield code: confirm each requirement maps to existing
code/tests, and record any gaps as new open items rather than building duplicate systems
(Ponytail Rule 13 — reuse before write).

## Technical Context

- **Language**: Python 3.13
- **Framework**: Kivy / KivyMD 2.0 (`MDButton`/`MDButtonText`, `style="text"`)
- **Platform**: Android API 21–33 (target SDK 33, min SDK 21) + desktop preview (Windows/Linux/macOS, 360×640 reference viewport)
- **Database**: SQLite WAL mode, single-writer `DatabaseWorker` daemon thread (`models/db_worker.py`)
- **Architecture**: MVC + coordinators in `app_core/`; `main.py` is a thin delegating shell
- **Entry Point**: `main.py` (~512 lines, must not grow)
- **Audio**: `audio_engine.py` → `decoder_manager.py` → `dsp_pipeline.py` → `audio_output.py` (desktop); `AndroidAudioEffectBridge` + foreground `MusicPlayback` service (Android)
- **Streaming providers**: JioSaavn (320 kbps), YouTube (yt-dlp extraction), Spotify (metadata only)
- **Tests**: standalone headless scripts under `tests/` (`KIVY_HEADLESS=1`); heavy suites run in GitHub Actions CI only
- **Telemetry**: `activity_telemetry.py` + `telemetry_service.py` + token-protected `telemetry_http.py`
- **Theming**: artwork-derived dynamic palette (`utils/theme_utils.py`, debounced)
- **Fonts**: bundled `fonts/NotoSansDevanagari.ttf` as `AppUnicodeFont`

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Gate | Status |
|---|---|---|
| I. Mobile-First, Single UI Mode | No desktop-mode/classic-theme branches; 360×640 baseline, constraint-based layouts | PASS — no `ui_mode` branching exists |
| II. Architecture — MVC with Coordinators | Business logic in `app_core/`; `main.py` not grown; single-responsibility services | PASS — spec adds no code |
| III. Threading & UI Invariants | No UI-thread I/O; `Clock.schedule_once` marshaling; `disabled` hidden overlays; explicit bar heights | PASS — documented as FR-021..FR-023 |
| IV. Test-First via Deterministic Tests | Risky logic has regression tests; 4-tier verification recorded | PASS — baseline maps requirements to existing suites |
| V. Minimalism — The Ponytail Ladder | Reuse existing code; no duplicate systems; shortcut markers | PASS — baseline adds docs only |
| VI. Audio & DSP Integrity | Lazy `scipy.signal`; progressive buffering; hardened extraction | PASS — documented as FR-006/FR-007/FR-025 |
| VII. Database Discipline | WAL + FK ON; single writer; `_safe_int` casts | PASS — documented as FR-004/FR-005/FR-024 |
| VIII. Feature Flags for Risk | Risky changes flagged, default OFF | N/A for docs-only baseline |
| IX. Unified Context & Traceability | Plan/diff/tests/rationale linked; `Why:` trailers | PASS — this plan + spec + checklist committed together |
| X. Verification Order | Fast checks first; heavy suites in CI only | PASS — verification section below follows it |

**Post-Phase 1 re-check**: unchanged — all artifacts are documentation/specification; no code paths modified.

## Project Structure

### Documentation (this feature)

```text
specs/001-baseline-specification/
├── spec.md              # Feature specification (WHAT/WHY)
├── plan.md              # This file
├── research.md          # Phase 0 — decisions & root-cause references
├── data-model.md        # Phase 1 — entities & relationships
├── quickstart.md        # Phase 1 — validation scenarios
├── contracts/           # Phase 1 — subsystem interface contracts
│   ├── provider-contract.md
│   ├── persistence-contract.md
│   └── android-media-contract.md
└── checklists/
    └── requirements.md  # Spec quality checklist (validated)
```

### Source Code (repository root — read-only reference)

```text
main.py                     # Delegating shell (do not grow)
app_core/                   # Coordinators (bootstrap, state, navigation, catalog, search, ...)
controllers/player_controller.py
models/                     # database.py, db_worker.py, track_model.py
services/                   # audio_engine, dsp_pipeline, buffer_manager, youtube_extractor,
                            # providers, lyrics, telemetry, recommendation, sponsorblock, ...
utils/                      # theme_utils, media_utils, content_filters, local_audio_utils
views/                      # main.kv + screens/*.kv (21), components.py, screens.py
android_src/org/shivam/music/MediaSessionBridge.java
service/main.py             # Android foreground playback service
tests/                      # 58 standalone headless suites
docs/kb/                    # Living Knowledge Base (ARCHITECTURE, DECISIONS, OPEN_ITEMS, ...)
```

**Structure Decision**: No new source structure. The baseline documents existing boundaries and
maps each functional requirement to current modules so downstream `/speckit.tasks` work is
verification-only unless a gap is found.

## Phase 0: Outline & Research

All Technical Context items are known from `docs/kb/ARCHITECTURE.md`, `docs/kb/DECISIONS.md`, and
source inspection — no `NEEDS CLARIFICATION` items remain. Decisions consolidated in
[research.md](research.md):

1. Baseline treated as **documentation + verification** of shipped behavior (Ponytail rung 1: does it need to exist? — no new runtime code).
2. Requirement → code/test traceability mapping instead of re-implementing features.
3. Gaps found during mapping are recorded in `docs/kb/OPEN_ITEMS.md`, not patched ad hoc here.
4. Verification stays 4-tier; only docs changed, so Unit/Headless/Device tiers are evidenced by existing suites.

**Output**: [research.md](research.md) — complete.

## Phase 1: Design & Contracts

**Prerequisites**: research.md complete — yes.

1. **Entities** → [data-model.md](data-model.md): Track, Playlist, UserProfile, AudioSession, LyricsData, EQProfile, with fields/relationships/validation sourced from `models/track_model.py`, `services/lyrics_service.py`, `playback_session` snapshot, EQ state.
2. **Interface contracts** → `contracts/`:
   - [provider-contract.md](contracts/provider-contract.md) — `BaseMusicProvider` search/details/stream/playlist + router arbitration rules.
   - [persistence-contract.md](contracts/persistence-contract.md) — `DatabaseWorker` write queue, async read helpers, WAL invariants, `_safe_int` guard.
   - [android-media-contract.md](contracts/android-media-contract.md) — MediaSession bridge, foreground service state snapshot, permission matrix.
3. **Quickstart** → [quickstart.md](quickstart.md): runnable validation scenarios (desktop preview, headless targeted tests, CI suite, device pass) with expected outcomes.

**Output**: data-model.md, contracts/*, quickstart.md — complete.

## Phase 2: Implementation

**Nature**: Verification & documentation alignment (no new runtime code expected).

1. `/speckit.tasks` generates a task list that:
   - Maps FR-001..FR-025 → existing module(s) + test suite(s) + verification tier.
   - Flags any FR with no matching test as a gap → new `OI-*` row (do not silently mark verified).
   - Confirms `main.py` size, `app_core/` boundaries, DB invariants, DSP lazy-imports against the constitution.
2. `/speckit.implement` executes the verification tasks: read code paths, run `ruff` + targeted headless tests locally, confirm CI suites cover the rest.
3. Any real gap becomes a separate Spec Kit feature (spec → plan → tasks) rather than an unplanned code edit under this baseline.

## Phase 3: Verification

- **Unit (local, i3 host)**: `ruff check` on touched files (docs-only → run `ruff check specs` is N/A; run `ruff check` on repo unchanged modules if code touched = none) + targeted test only if an FR mapping exposes a suspicious gap.
- **Integration/Headless (CI)**: `.github/workflows/test.yml` already runs ruff, KB parity, parallel unit/integration/Hypothesis, pytest — no new suites required for docs.
- **Device**: not re-triggered — baseline references existing `docs/device_pass/*` evidence; no runtime change means no new APK.
- **Performance telemetry**: references `docs/performance/*` baselines; no measurement change.

**Physical testing**: not performed for this change (documentation-only). Existing device evidence is
cited by reference, not re-created.

## Rollback Plan

1. `git revert` the spec commit(s) on `001-baseline-specification`; `.specify/` infrastructure stays (it is tooling, not app code).
2. Delete `specs/001-baseline-specification/` if the baseline is being replaced by a different feature numbering.
3. No database migration, no APK, no runtime flag involved — rollback risk is zero for the application.

## Complexity Tracking

No constitution violations. No new dependencies, modules, or runtime paths are introduced.
