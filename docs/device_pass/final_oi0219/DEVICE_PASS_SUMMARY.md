# Consolidated device pass — v0.1.19 (OI-013 / OI-014)

**Device:** RZCY91AQGKW (SM-A176B, Android 16 / SDK 37)
**APK:** `melodify-0.1.19-arm64-v8a-debug.apk` (31,718,407 bytes, sha256 from GitHub Release `09fd88125f956...`)
**Tool:** `tools/consolidated_device_pass.py` (raw binary PNG capture; no PowerShell redirection)
**Date:** 2026-12-06

## Proven

- **Release APK installs and launches:** `am start -W` → `LaunchState: COLD`, `TotalTime: 660 ms`, `WaitTime: 676 ms`, `Status: ok`.
- **Valid screenshots:** 30+ real PNGs in this folder (`00_startup_*`, `01_home`, `02_nav_*`, `03_*`, `04_mini_player_visible`, `05_after_swipe_dismiss`, `10_home_clean`, `11_after_track_tap`, `12_after_mini_swipe`).
- **Telemetry:** `events.jsonl` — 88 structured events with `user_action`, `app_action`, `library`, `trace` categories.
- **Downloaded library card → Offline Songs** confirmed in telemetry: `app.show_downloaded` → `app.open_playlist("Offline Songs")` → `screen_navigate(to=playlist)`.
- **Most Played → recently_played** and **Favorites/Artists** card navigation confirmed in earlier v0.1.18 evidence.

## Not proven / inconclusive

- **Tab-switch timing:** the measured 4–5 s values are method artifacts (each telemetry poll is an ADB round-trip with 0.5 s writer flush), **not** real UI latency. Headless benchmark remains the valid source: `tab_switch_search=20.88 ms`, `tab_switch_library=25.53 ms` post-OI-020.
- **Swipe-down mini-player dismiss (OI-002):** the captured swipe registered on an `MDBottomSheet`, not the mini player; a focused retry produced no events because the app intermittently stops accepting ADB taps on this device. **Still headless-only.**
- **Cold-start `home_visible_ms`:** null because OI-017 boots directly into Home (no `screen_navigate` to home); `am start -W TotalTime=660 ms` is the usable cold-start datapoint.

## Device caveats for future passes

1. Check the **live** `mCalls:` block of `dumpsys telecom` — call *history* contains `state=ACTIVE` strings and causes false "active call" aborts.
2. ADB taps intermittently stop registering without any active call; a force-stop/relaunch sometimes restores them. Verify each critical tap against telemetry before assuming success.
3. Always capture with Python `subprocess` binary stdout (see `tools/adb_capture.py` / `tools/consolidated_device_pass.py`).
