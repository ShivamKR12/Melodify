# OI-071 device verification — 2026-12-20

- Device: `RZCY91AQGKW` (SM_A176B, Android 17 / API 37), ADB serial attached locally.
- APK: CI artifact from workflow run `50627892575`, commit `471aaea`
  (`melodify-0.1.24-arm64-v8a-debug.apk`), installed via full `adb uninstall` + `install -r`.
- Harness: `python -X utf8 tools/consolidated_device_pass.py --apk <apk> --out-dir <capture> --serial RZCY91AQGKW` — exit 0, all full-pass telemetry keys present:
  `am_start_W, home_visible_ms, switch_to_search_ms, switch_to_library_ms, switch_to_home_ms, card_favorites, card_artists, card_most_played, card_downloaded, swipe_dismiss_events, sheet_back_touch_restored, library_favorites_after_sheet`.
- Screenshots retained here are cropped top/bottom bar regions from the full 1080x2340 captures.
- Verdict: headers and the search pill start below the status bar; the bottom-nav surface stops
  above the 3-button nav bar (no gray strip inside it); IME focus and background/resume show no
  black status band; Player's dark backdrop extends behind the transparent bars.
- Observation (not part of OI-071): Player status-bar icons render dark on the dark backdrop;
  this follows DEC-052's palette-derived polarity with targetSdk 33 on API 37 — contrast polish
  remains a separate follow-up.
- Full 87 MB capture set (including `system_state_probe_*` dumps) remains in the local temp
  workspace only; `Review_Package/` was not modified.
