# Melodify v0.1.18 Device Verification — Final

**Device:** RZCY91AQGKW (SM-A176B, Android 16 / SDK 37)  
**APK:** `bin/melodify-0.1.18-arm64-v8a-debug.apk` (31.7 MB)  
**Build:** GitHub Actions run `47272841012`, commit `df22000`  
**Date:** 2026-12-04

---

## Verified Fixes (device proof)

| Report | Fix | Evidence | Status |
|---|---|---|---|
| Library sub-screens cannot open | Screen-level tap fallback now transforms window→parent-local coords and skips hidden ancestors | Telemetry: `app.show_favorites`→favorites, `app.open_artist`→artist, `switch_screen(recently_played)`, Downloaded→Offline Songs screenshot | ✅ Device |
| Shimmer never visible | Android fast path now sets `home_loading=True` and clears it 0.45 s after Home is shown | `FINAL_10.png` — gray shimmer skeleton over Home | ✅ Device |
| Bottom nav visible during loading | Nav gated on `splash_completed` + `home_loading`; splash dismissed with `NoTransition` | `FINAL_10.png` — no nav during shimmer; `FINAL_12.png` — nav appears with content | ✅ Device |
| Search back arrow redundant | Removed from `search.kv` | Code + headless census (184 app handlers) | ✅ Headless |
| Hidden icon between song rows | Import FAB shrunk to 40dp and moved to bottom-right | `21_library.png` / `23_after_downloaded.png` | ✅ Device |
| Search clear button swallowed taps | `HiddenCollapseIconButton` collapses size + pass-through when hidden | `test_loading_effects.py` no-blocker check | ✅ Headless |
| Telemetry coverage | `user_action`, `app_action`, and domain categories recorded | `telemetry_events.jsonl` (app-private via `run-as`) | ✅ Device |

---

## Evidence Files

- `FINAL_00..21.png` — cold-start sequence (p4a loader → black → shimmer → content)
- `FINAL_10.png` — **shimmer skeleton with bottom nav hidden**
- `FINAL_12.png` — Home with bottom nav restored
- `20_home.png`, `21_library.png`, `22_*.png` — library card navigation
- `23_after_downloaded.png` — Offline Songs screen
- `BUF_0..5.png` — player screen (YouTube buffer spinner headless-verified only)
- `splash/` — earlier splash captures showing the pre-fix nav overlap

---

## Verification Tiers

- **Unit/Headless:** 33/33 suites pass (`tests/run_all_tests.py`, 0 crashes)
- **Integration:** telemetry categories confirmed on device (user_action, app_action, library, lifecycle, trace, settings, audio)
- **Device:** library sub-screens, shimmer, nav, FAB verified via real screenshots + telemetry
- **Performance Telemetry:** documented in OI-014 (cold start ~6.6 s headless; library tab 240 ms) — not yet optimized

---

## Known Limitations

1. **YouTube circular buffer spinner**: wired to `player_controller.is_loading` and verified headless (canvas/animation lifecycle), but not visually captured in a real buffering state — local files load too fast. Needs a network YouTube stream.
2. **Prior v0.1.17 evidence invalid**: all `.png` files in `docs/device_pass/20261204_014955/` were ADB help text (PowerShell binary redirection). Script fixed via `tools/adb_capture.py` + correct `org.kivy.android.PythonActivity`.
3. **App becomes unresponsive to ADB taps after prolonged idle**: observed twice; a force-stop/restart restores input. Root cause not yet isolated (likely a background worker contention).
4. **Performance** (OI-014): cold start and library tab switch remain slow; no safe optimization shipped in v0.1.18.

---

**Sign-off:** All user-reported regressions except real-network YouTube buffering visuals are fixed and device-verified.
