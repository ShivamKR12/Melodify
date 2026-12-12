# Quickstart: Baseline Validation Guide

**Feature**: `001-baseline-specification` | **Date**: 2026-12-12

Runnable validation scenarios that prove the baseline requirements hold. This is a **validation
guide only** — no implementation code. All commands follow the repo's verification order
(fast → slow; heavy suites on CI, never on the i3 Windows host).

## Prerequisites

```powershell
pip install -r requirements.txt     # Python 3.13
# ffmpeg must be on PATH (desktop audio)
```

## Scenario 1 — Desktop preview boots to Home (FR-001, FR-015, FR-016)

```powershell
python main.py
```

- **Expected**: single branded presplash (`#FAFAFC`) → Home screen, 360×640 reference viewport,
  bottom nav + playback bar at explicit heights, no classic/desktop-mode artifacts.
- **Devanagari check**: play any Hindi track; lyrics/titles render via `AppUnicodeFont` (no tofu).

## Scenario 2 — Targeted headless tests, local (fast)

```powershell
ruff check .
python tests/test_db_worker_wal_fk_unicode.py
python tests/test_provider_contracts.py
python tests/test_audio_dsp_pipeline.py
python tests/test_playlist_async_population.py
```

- **Expected**: all PASS under `KIVY_HEADLESS=1` (each script sets it + `sys.path` itself).
- These are the **only** heavy-ish tests allowed locally; anything larger goes to CI.

## Scenario 3 — Full headless suite, CI (medium)

```powershell
git -c http.sslBackend=openssl push
# then watch: .github/workflows/test.yml on ubuntu-22.04
```

- **Expected**: ruff + KB parity + parallel unit/integration + Hypothesis + in-process pytest
  all green. Do NOT run `tests/run_all_tests.py --all` or `pytest tests/` locally.

## Scenario 4 — Android build + install (device)

```bash
# Linux/WSL only
cd Melodify && buildozer android debug
adb install -r bin/*.apk
# full pm uninstall first if buildozer.spec changed (signing key rotates)
```

- **Launch**: `adb shell am start -n org.kivy.android/.PythonActivity`
  (**never** `.MainActivity`).
- **Expected** (Media contract): MediaStyle notification with artwork + transport controls,
  lock-screen/Now Bar metadata, headset play/pause works, foreground `MusicPlayback` service
  running, playback survives backgrounding.

## Scenario 5 — Consolidated device pass (evidence)

```powershell
python tools/consolidated_device_pass.py
```

- **Expected**: binary-safe screenshots (Python `subprocess` capture, **not** PowerShell `>`),
  logcat with `0` error events, telemetry captured. Save to the review package.
- Headless passes NEVER substitute for this tier (touch, ripple, frame pacing, glyphs, DSP,
  lifecycle are device-only proofs).

## Scenario 6 — Performance baseline (telemetry)

```powershell
python -X utf8 tests/benchmark_screen_performance.py new [TAG]
```

- **Expected**: raw JSON + Markdown appended to `docs/performance/` (keep every historical record).
- Compare against `docs/performance/PERFETTO_ANALYSIS_*.md` baselines (e.g. OI-029: warm tab
  switches 12–20 ms; `player->lyrics` ~12–16 ms prewarmed).

## Mapping to success criteria

| SC | Proven by |
|---|---|
| SC-001/002/005 | Scenario 6 + Scenario 1 |
| SC-003 | Scenario 2 (`test_youtube_buffering_and_progressive_streaming.py` in CI) + Scenario 4 |
| SC-004 | Scenario 6 (memory after 1 h) + CI performance jobs |
| SC-006 | Scenario 2 (`test_lyrics_engine_and_math.py`) + Scenario 4/5 |
| SC-007 | PR review gate (docs-only baseline → no delta) |
| SC-008 | Scenarios 2 + 3 + 5 (4-tier board in `docs/kb/OPEN_ITEMS.md`) |
| SC-009 | Scenario 3 (ruff + contract tests) |
| SC-010 | Scenario 3 + 5 |
