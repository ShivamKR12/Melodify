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

## Loading effects (HTML demos → Kivy)
- [x] YouTube-style buffering spinner (58dp ring, 1.25s rotation, 1.45s grow/shrink arc via `dashes`, `BUFFERING` caption) applied to all existing loading states.
- [x] Shimmer skeleton loader (1.65s clipped gradient sweep + reusable card/row/list primitives) applied to Home, search, album, podcasts and lyrics loading states.
- [x] `tests/test_loading_effects.py` added (8 checks); master battery now 29 suites, all green. Headless only — sweep clipping/frame pacing still need device proof.
- [ ] Reduced-motion / pause / 2x speed controls from the demos are deliberately not ported (no Kivy media-query; hidden widgets already stop animating).

## Responsiveness & frame pacing study (2026-12-01)
- [x] Research saved: `docs/performance/RESPONSIVENESS_AND_FRAME_PACING_2026-12-01.md` (source principles + full Melodify code mapping + gaps).
- [x] `AnimatedBackground` reuses one preallocated vertex buffer; tick output verified identical by `tests/test_performance_principles.py`.
- [x] Telemetry records 120 Hz (8.33 ms) and 144 Hz (6.94 ms) frame budgets alongside 60 Hz counters.
- [x] Forgotten favorites + daily mix DB reads folded into the off-thread Home prefetch snapshot.
- [x] Late search responses from older queries are ignored; suggestions read an in-memory history cache (no SQLite on keystrokes).
- [x] New suite registered: master battery is now 30 suites, all green (209.18s).
- [ ] Runtime adaptive bitrate, true LRU caching, cursor pagination, shader/GPU background rewrite and native RenderThread integration remain open; none are device-verified and most need a device build.

## Build / verification
- [x] Tagged `v0.1.16` and pushed; CI build running. Warm-cache timing to be read from Actions log.
- [ ] No new tag yet: loading effects are committed to `main` only. Per `RULES.md` §4, wait for the device to reconnect and batch into one next-version APK with the unverified v0.1.16 fixes.
- [ ] Device: install v0.1.16, telemetry user-action events, WiFi export, library cards/rows/back, UP NEXT close X/Back, scroll stop, Hindi lyrics, foreground service, screenshots/logcat — blocked until phone reconnects.
- [ ] Refresh Review_Package + ZIP with new evidence.

## Notes
- Old history import confirmed: 54 subtree commits preserved; new repo has 58 total commits at time of writing.
- No claim of device verification until an actual on-device observation is saved.
