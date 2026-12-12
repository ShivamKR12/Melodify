# Research: Baseline Specification

**Feature**: `001-baseline-specification` | **Date**: 2026-12-12

## Research Questions & Resolutions

### RQ-1: Should the baseline feature generate new runtime code?

**Decision**: No. The baseline documents and verifies shipped behavior only.

**Rationale**: The Melodify application already implements every capability in scope
(`docs/kb/ARCHITECTURE.md`, `docs/kb/OPEN_ITEMS.md` show OI-001..OI-033 shipping device-verified).
Ponytail Rule 13, rung 1: "Does it need to exist?" — duplicating existing behavior as new code
would violate Rule 2 (architectural integrity) and Rule 11 (outcomes over output).

**Alternatives considered**:
- Re-implementing features spec-first: rejected — high regression risk, zero user value.
- Skipping the baseline entirely: rejected — later features would lack a traceable reference spec.

### RQ-2: How should requirements map to proof?

**Decision**: Each FR maps to (a) implementation module(s), (b) test suite(s), and (c) the highest
achieved verification tier, recorded in `tasks.md`.

**Rationale**: The repo's mandatory standard distinguishes Designed / Implemented / Headless /
Device (`GEMINI.md` §20–§25, `docs/kb/OPEN_ITEMS.md` legend). The baseline must not claim Device
verification it cannot cite.

**Sources**: `docs/kb/ARCHITECTURE.md` (module map), `tests/` (58 suites), `docs/device_pass/*`
(device evidence), `docs/performance/*` (performance baselines).

### RQ-3: Which persistence contract is authoritative?

**Decision**: `models/db_worker.py` single-writer queue + thread-local WAL read connections, as
recorded in DEC-006 and `docs/kb/ARCHITECTURE.md` §3. UI-thread reads must use the async helpers
(`get_recently_played_async`, `get_active_playlist_tracks_async`, …) introduced under OI-031/OI-032.

**Rationale**: Synchronous SQLite reads on the UI thread caused measured 130–250 ms cold-build
stalls (OI-031) and a 2.4 s playlist stall (OI-032). The async contract is now the verified norm.

**Alternatives considered**: legacy `DB_LOCK` helpers — retained only for legacy read paths, not
for new work.

### RQ-4: Which provider contract is authoritative?

**Decision**: `services/music_provider_base.py::BaseMusicProvider` (`search`, `get_track_details`,
`get_stream_url`, `get_playlist`) arbitrated by `MusicProviderRouter`; Spotify stays
metadata-only and is resolved to JioSaavn/YouTube audio.

**Rationale**: Implemented and contract-tested in `tests/test_provider_contracts.py` and
`tests/test_multi_source_providers.py`; `utils/content_filters.py` applies globally (OI-020).

**Alternatives considered**: per-screen ad-hoc provider calls — rejected (violates Rule 2).

### RQ-5: Which Android media contract is authoritative?

**Decision**: `android_src/org/shivam/music/MediaSessionBridge.java` + `service/main.py`
foreground service, mirrored in Kivy via `services/android_media_lifecycle.py` with
`PlaybackSessionSnapshot` persisted for restore (DEC per ARCHITECTURE.md §2, `GEMINI.md §23`).

**Rationale**: Device-verified under OI-003 (notification, lock screen/Now Bar, headset buttons).

**Alternatives considered**: pure-Python notification shims — rejected (no MediaSession/Media3 parity).

### RQ-6: How is verification ordered given the i3 host constraint?

**Decision**: Local = `ruff` + one targeted headless test; heavy suites (full run_all, unbounded
Hypothesis, pytest, mutmut) run only on GitHub Actions `ubuntu-22.04` (`AGENTS.md` critical rule).

**Rationale**: `spawn` overhead on Windows makes full local runs an order of magnitude slower than
forking CI runners; Rule 9 (verification order) and OI-018 captured this.

### RQ-7: What counts as a gap?

**Decision**: An FR is a gap if no existing test suite exercises its acceptance path AND no device
evidence is cited. Gaps become new `OI-*` rows in `docs/kb/OPEN_ITEMS.md`; they are not marked
verified and not patched inside this baseline.

**Rationale**: Matches the 4-tier discipline and the exit rule in `AGENTS.md` ("a change is done
only when stages 1–5 are complete and recorded").

## Resolved NEEDS CLARIFICATION Items

None remained after Technical Context was filled from `docs/kb/ARCHITECTURE.md`.

## Key References

- `docs/kb/ARCHITECTURE.md` — module boundaries, auto AST map
- `docs/kb/DECISIONS.md` — DEC-002 (thin `main.py`), DEC-006 (DB worker), DEC-021/023 (startup), DEC-029/030/031 (QA layer)
- `docs/kb/OPEN_ITEMS.md` — OI-003 (Android media), OI-018 (CI), OI-029 (transitions), OI-031/032 (async DB reads)
- `GEMINI.md` §6–§25 — invariants and verification standards
- `.specify/memory/constitution.md` — ratified project constitution (v1.0.0)
