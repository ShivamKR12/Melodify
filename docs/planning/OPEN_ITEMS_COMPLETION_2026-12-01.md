# Open items completion checklist (2026-12-01)

## Decision
Work code-fixable items first, batch them into one APK, then run one consolidated device pass. Device is currently disconnected.

## Confirmed defects
- [x] UP NEXT close X / hardware Back do not dismiss the sheet (device-confirmed v0.1.11). Fixed: `_sheet_is_open()` covers all KivyMD states, direct `on_touch_up` close binding added, regression test passes.
- [ ] Library cards/rows/back fallback shipped in v0.1.15 but never device-installed. Needs device pass after next build.

## Phase 2 (responsiveness) — code-fixable
- [x] Startup DB reads off UI thread: `CatalogCoordinator.prefetch_home_db_async()` + cached snapshot applied on main thread.
- [x] Duplicate desktop stream transfer: **documented deliberate trade-off** (playback + cache use separate connections); no shared source implemented.
- [x] Real decoder-stall telemetry: `_update()` now passes `decoder_stalled` to `BufferManager.update_playhead()`.
- [x] Global `Animation` monkey patch removed; native Kivy 2.3.1 implementation used, animation-heavy suites pass.
- [ ] Perfetto capture plan (device-dependent; trace not captured).

## Phase 3 (platform)
- [x] Foreground service confirmation: `ActivityManager.getRunningServices()` foreground check replaces optimistic flag on device; mocked-JNI CI fallback retained.
- [x] Target API 33 → 36: **decision recorded** — keep 33 for this debug APK; switch to 36 before any Play release (avoids unnecessary SDK cache invalidation now).
- [x] Platform feature matrix documented in `Review_Package/01_Project_Overview/Known_Issues.md`.

## Build / verification
- [ ] Tag a Melodify APK after fixes (v0.1.16) and measure warm CI cache.
- [ ] Device: install, telemetry user-action events, WiFi export, library cards/rows/back, scroll stop, Hindi lyrics, foreground service, screenshots/logcat.
- [ ] Refresh Review_Package + ZIP with new evidence.

## Notes
- Old history import confirmed: 54 subtree commits preserved; new repo has 58 total commits at time of writing.
- No claim of device verification until an actual on-device observation is saved.
