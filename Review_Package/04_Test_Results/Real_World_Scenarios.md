# Real-world scenario tests — planned, not yet executed

These are user-journey tests requested for the next review. None has been executed against v0.1.9 because the phone was disconnected. They are recorded here with explicit measurement points so results can be added without redesigning the tests.

## Scenario 1 — Unstable internet during playback

Status: **Not started** (headless local-HTTP 403→200 recovery test exists, see `test_youtube_extraction_resilience.py`).

1. Launch app, search a real track, start playback.
2. Throttle or interrupt connectivity (Android developer options / network switch).
3. Restore connectivity.
4. Observe recovery.

Measure: buffer safety seconds, stall count/duration, retry and stream-refresh counts, decoder recovery, UI responsiveness (frame p95), playback-state consistency.

## Scenario 2 — Background playback

Status: **Not started** (mocked JNI suite exists; `foreground_service_active: false` in last device probe).

1. Start a song, lock phone, wait several minutes.
2. Pause/resume via notification controls.
3. Disconnect Bluetooth headphones; reconnect.
4. Reopen app.

Measure: audio continuity, foreground service lifecycle, notification/media-button behaviour, audio focus, state restoration.

## Scenario 3 — Heavy UI activity

Status: **Partially exercised headlessly** (`test_comprehensive_audit.py`, `benchmark_screen_performance.py`); device run **not started**.

1. Home with multiple shelves; scroll rapidly both directions.
2. Open/close player repeatedly.
3. Change theme while artwork loads.
4. Navigate to synchronized lyrics.

Measure: frame-time distribution, missed frames, memory allocation, image loading, duplicate callbacks, touch routing.

## Additional lifecycle scenarios (planned)

- Incoming call during playback → audio focus duck/loss/regain.
- Headphone unplug → pause; replug → resume state.
- Network switch Wi-Fi ↔ mobile → stream re-resolution.
- Process termination and restore from SQLite snapshot.
- Device rotation where layout supports it (reference design is portrait; constraint-based layouts are used).

Each scenario should produce a logcat extract, a Perfetto trace for any stutter, and a pass/fail note in `Device_Test_Results.md`.
