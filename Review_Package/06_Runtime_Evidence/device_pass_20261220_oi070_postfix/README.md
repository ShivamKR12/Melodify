# Device Pass — OI-070 postfix verification (2026-12-20)

- **Device:** SM_A176B (RZCY91AQGKW), Android (on-device), USB adb
- **APK:** melodify-0.1.24-arm64-v8a-debug.apk (CI Build run 50598954804, branch eat/telemetry-events-oi048-reverify, commit a7295d which includes OI-070 fix)
- **Tool:** python -X utf8 tools/consolidated_device_pass.py --apk <apk> --phases=search_ime,background_resume,library_sheet --out-dir <this folder>
- **Result:** Pass completed all phases; tool exited non-zero only because some telemetry markers were empty (switch_to_search_ms, switch_to_library_ms, switch_to_home_ms, card_downloaded, swipe_dismiss_events) — instrumentation gaps, not a freeze/crash.

## Key checks (from results.json)
- m_start_W: COLD launch OK (TotalTime: 421, WaitTime: 428)
- home_visible_ms: 9604.6
- card_favorites: tap + screen_navigate + screen_switch_complete
- card_artists: tap observed
- card_most_played: tap observed
- card_downloaded: no telemetry marker (instrumentation gap)
- swipe_dismiss_events: no telemetry marker (instrumentation gap)
- sheet_back_touch_restored: true
- library_favorites_after_sheet: true

## OI-070 relevance (SDLThread touch-up freeze)
- Scripted tap/navigation/sheet/search-IME/background-resume flows completed without app freeze.
- Scanned all captured logcat.txt files for FATAL EXCEPTION, ANR, Traceback, SDLThread stall, main_thread_stall: **0 hits**.
- Evidence supports OI-070 fix (no freeze observed in exercised flows). Not a claim of exhaustive device verification for every hardware scenario.

## Artifacts
- 38 real PNG screenshots (1080x2340)
- esults.json, vents.jsonl
- state_capture_* / system_state_probe_* host+device probe folders (logcat/dumpsys/correlation reports)
