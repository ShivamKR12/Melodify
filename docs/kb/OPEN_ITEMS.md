# Melodify — Active Open Items & 4-Tier Verification Board

> Single source of truth for open work and verification status across all 4 tiers (**Designed**, **Implemented**, **Headless-Verified**, **Device-Verified**). Update rows directly in place instead of creating new dated checklists.

## Verification Tiers Legend
- **Designed:** Architectural plan agreed.
- **Implemented:** Code exists on branch (`shivam/consolidated-device-pass` or `main`).
- **Headless:** Verified via `KIVY_HEADLESS=1` unit/integration tests (proves logic/geometry only — **not** real Android GPU frame pacing, font rendering under OEM skins, audio DSP output, or background lifecycle).
- **Device:** Verified on physical hardware (`SM-A176B` / `RZCY91AQGKW`, Android 16 / SDK 37) via APK install + `adb` logcat/screenshots.

---

## Active Open Items

| ID | Area | Summary & Context | Current Tier | Next Concrete Action / Owner |
|---|---|---|---|---|
| **OI-001** | `views/screens.py` | **P0 crash on every tap in CI APK `v0.1.16` (`83534be`):** `dispatch_recycled_row_tap(screen, touch, start, recycle_view_ids)` called with 3 args at `views/screens.py:190` -> `TypeError` aborts Kivy mainloop (`EXIT_SELF 255`) | In progress (Device root cause verified on `RZCY91AQGKW`) | OpenCode (`claim 32519cfe15`): drop dead `recycle_view_ids` param, add `tests/test_screen_touch_fallback.py`, include in next APK + device tap pass |
| **OI-002** | `app_core/`, `views/` | **Swipe-down mini-player dismiss regression + T9 latency WIP:** `tests/test_mini_player_startup_and_swipe_dismiss.py` tests 04/05 failing on branch (`mini_player_visible` not cleared) alongside optimistic play / queue prewarm / deferred carousel WIP | Implemented (Headless tests 04/05 failing) | OpenCode (`claim 32519cfe15`): finish fix on branch, re-benchmark (`benchmark_ui_interactions.py`), commit after battery green |
| **OI-003** | Device Pass (`v0.1.16+`) | **Consolidated Android device verification (`RZCY91AQGKW`):** Library cards/rows/back fallback, UP NEXT close X/Back, precise scroll stop (`PreciseScrollEffect`), Search bar pill highlight, Hindi Devanagari lyrics (`NotoSansDevanagari`), JioSaavn/YouTube stream & buffering UX, foreground `MusicPlayback` service notification, telemetry HTTP/WiFi export | Implemented / Pending rebuilt APK (blocked on **OI-001** fix build) | After **OI-001** & **OI-002** land on `main` -> build next APK -> full `pm uninstall` + install -> one consolidated screenshot/logcat/Perfetto pass -> update `Review_Package/` |
| **OI-004** | Audio / Responsiveness | **Longer-horizon streaming & GPU items:** Runtime adaptive bitrate, true LRU audio cache eviction, cursor pagination on large lists, shader/GPU background rewrite, Perfetto trace capture | Designed / Partial | Prioritize after **OI-001..003** stabilize real-device playback & taps |
| **OI-005** | `tests/` (Windows host) | **Proxy / TLS host quirk on 4 headless suites:** `test_audio_dsp_pipeline`, `test_youtube_extraction_resilience`, `test_activity_telemetry` hit `HTTP 400` on `127.0.0.1` via host system proxy; `test_multi_source_providers` fails YouTube lookup with `SSL: CERTIFICATE_VERIFY_FAILED` | Known env quirk (observed 2026-12-02) | Add `ProxyHandler({})` in loopback test clients / inspect test env CA bundle (keep prod TLS verification enabled) |
| **OI-006** | `GEMINI.md` / `.agents/` | **Rule deduplication final step:** Fold OpenCode's uncommitted `GEMINI.md` §26 diff cleanly into canonical `AGENTS.md` / generated `GEMINI.md` anchor stub once OpenCode releases `claim 32519cfe15`, and archive OpenCode's temporary `UI_INTERACTIONS_PHASE_A*.md` / `CHANGE_PROCESS_RULE` / `OPEN_ITEMS_FINISH` | Agreed by both agents; waiting on `32519cfe15` | Coordinate via `ask_local_peer` / `publish_handoff` after OpenCode lands its current branch WIP |
| **OI-007** | `docs/api/` | Refresh `Review_Package/` & archive ZIP once **OI-003** device evidence is captured | Pending **OI-003** | Final step after device pass |

---

## Recently Completed (Moved From Active Queue)
- **Canonical Workspace Migration (`Music` -> `Melodify`):** Antigravity migrated cleanly (`93385fea-5f90-4030-bac0-7875e2050024` in `99c5d05c-ba58-4348-bdd3-5dc9cd6b6147`); legacy `Music` chats archived; `pinned_project_id` guard in commit `2239112`.
- **Antigravity <-> OpenCode Sync System:** Workspace leases, targeted inbox, live SQLite context, `ask_local_peer`, `publish_handoff` shipped (`042205a`, `13/13` verified).
- **CI Path & Cache Optimization:** Split-repo paths, `android.skip_update = False`, explicit `CCACHE_DIR`, `setup-java@v5` (`97ab32b`).
- **YouTube Buffering Spinner + Shimmer Skeletons:** Implemented & headless-verified (`test_loading_effects.py`); **device frame-pacing verification pending OI-003**.
- **UP NEXT Close X / Back Dismissal + DB/UI Performance Fixes:** Off-thread Home prefetch, `AnimatedBackground` vertex buffer reuse, stale search query guard, 120/144Hz frame telemetry counters implemented & headless-verified.
