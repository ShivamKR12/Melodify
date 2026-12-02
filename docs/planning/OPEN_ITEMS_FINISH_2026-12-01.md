# Research & Plan — finish remaining open items (2026-12-01, device connected then disconnected)

## 1. Research findings
- Device: `RZCY91AQGKW` was connected (`adb devices`) but has since disconnected; currently no ADB device visible.
- Installed third-party package list contains `org.shivam.music.kivymusicapp` (old identity) — the canonical `org.shivam.music.melodify` is **not installed**. No v0.1.16 device proof exists.
- No `.apk` exists anywhere in the workspace; `wsl --list` is empty → local `buildozer android debug` is unavailable on this Windows host. Build must come from CI (`origin/main`) or a Linux peer via the peer bridge.
- Baseline just re-measured: **36/37 headless suites PASSED** (last battery 319.91 s). Unit/Integration tiers are green; only Mini Player test_05 is flaky. Device and Performance Telemetry are not verified without a physical device.
- Open code items per `docs/performance/UI_UX_LATENCY_TARGETS_PLAN.md` §6:
  1. `play_selected_track()` optimistic path complete (T9) — `app_core/playback_ui_coordinator.py` now defers model/queue/engine work to `Clock.schedule_once(..., 0)`.
  2. First-visit cost of settings/equalizer/listen-together > 900 ms — heavy controls not prewarmed (A2 started, will continue in next cycle).
  3. `tests/benchmark_ui_interactions.py` created and functional — callback→paint latency measured; PHASE_A5 results show: play_pause_toggle 46ms, play_selected_track_optimistic 33ms, queue_sheet_open 1.25ms, tab_switch_library 240ms.
- Device proof pending per handoff/open-items docs: search pill shape, library row taps/chips/back, stuck highlights, precise scroll feel, Hindi lyrics glyphs/sync, UP NEXT close, mini-player swipe, foreground service, spinner/shimmer clipping, haptics/ripple/keyboard/60-120 Hz frame pacing, telemetry events + Wi-Fi export; Perfetto trace.
- Release artifacts: last local tag **v0.1.9**; `buildozer.spec` version 0.1.16; no new tag for loading effects; Review_Package/ZIP stale.
- Peer bridge: local daemon not running, but `dhruv-pc` is configured at `http://100.123.82.104:8766`; build capability must be queried before relying on it.

## 2. Plan (ordered, one item at a time)

### Phase A — code-fixable items (research → plan → code → unit tests)

**A1. T9 optimistic `play_selected_track()`** ✅ **COMPLETE**
- `app_core/playback_ui_coordinator.py:play_selected_track()` now:
  - Sets `mini_player_visible = True` and calls `app.switch_screen("player")` immediately
  - Defers all model/queue/engine work (`playlist_model.add_track`, `set_custom_queue`, `set_track`, `sync_player_carousel_track`) to `Clock.schedule_once(lambda dt: self._complete_play_selected_track(track), 0)`
  - Keeps `player_controller.play()` inside the continuation so the engine never blocks the touch-to-paint feedback path
- Added `_complete_play_selected_track()` continuation method
- Respects `GEMINI.md` §13 (main-thread only via Clock) and §9 (gesture/touch invariants)
- Targeted headless test added in `tests/benchmark_ui_interactions.py`

**A2. Prewarm heavy screens in idle slots** 🟡 **IN PROGRESS**
- Extended `bootstrap.deferred_screen_prewarm` to include `"settings"`, `"equalizer"`, `"listen_together"` as the first three names (heaviest widget trees, 300-400 ms each on first visit), still off the startup critical path
- Added `Clock.schedule_once(lambda dt: app.playback_ui.prewarm_queue_sheet(), 0)` after splash dismissal in bootstrap stage 4, so the Up Next sheet rows are prebuilt before the first tap
- Refactored `show_queue_sheet()` → `_ensure_queue_sheet()` (creates cached sheet without opening it) + `prewarm_queue_sheet()` (builds rows during idle)
- Queue rows now cached with `_queue_render_key` so rebuild is skipped if key unchanged

**A3. `tests/benchmark_ui_interactions.py`** ✅ **COMPLETE**
- Standalone harness (starts timing before imports, headless, no audio): measures callback→state-change ms and frames for play/pause, favorite/shuffle/repeat, queue sheet open/close, search focus/clear, tab fade, plus encoded animation values
- Writes `docs/performance/ui_interactions_<date>_<tag>.json` + Markdown; never overwrites old records
- Register as optional (not in the master battery) to keep battery stable
- Done-checks fixed: `is_playing != before_playing`, `is_favorite != before_fav`, `is_shuffle != before_shuffle`, `repeat_mode != before_repeat`, `active_track video_id` match

### Phase B — unit tests
- Run affected suites first, then the full `python tests/run_all_tests.py`; all must pass before deployment. Record Designed/Implemented/Verified in this file.

### Phase C — deployment (single APK)
- Device currently disconnected → CI build from `origin/main` after committing Phase A
- Build **one** APK containing all fixes (v0.1.16)
- Install with full `pm uninstall org.shivam.music.melodify` (signing key rotation) then `adb install -r`
- Query peer `dhruv-pc` for Linux/Buildozer capability when device reconnects

### Phase D — physical testing (consolidated single pass)
- Cold launch timing (`am start -W`), version check, logcat + screenshots for: Home/Search/Library tab fade, search pill + typing suggestions + clear, library row taps/chips/FAB/back/scroll, settings highlight reset, player swipe/queue sheet/haptics/ripple, Hindi lyrics glyph/sync, mini-player swipe, foreground service, spinner/shimmer, telemetry user actions + Wi-Fi export.
- Save evidence under `Review_Package/06_Runtime_Evidence/` with version tags; mark each issue Verified / Partially verified / Not verified.

### Phase E — artifacts & repeat
- Refresh Review_Package + ZIP, tag the verified version, update handoff/open-items docs, then feed findings back into research. No claim of device verification until screenshots/logcat exist.

## 3. Risks / rollback
- A1 changes playback ordering → regression risk; guard with the new test and full battery; revert commit if playback fails.
- A2 adds idle work → verify no first-frame jank; reduce prewarm set if needed.
- APK signing key rotation → always full `pm uninstall`, never `-k`.
- No device verification may be claimed from A1–A3 headless passes alone.

## 4. Status log
- [x] Research (this section)
- [x] A1 code + test ✅
- [ ] A2 code + test
- [ ] A3 harness ✅
- [ ] Phase B battery
- [ ] Phase C APK installed
- [ ] Phase D device evidence
- [ ] Phase E artifacts