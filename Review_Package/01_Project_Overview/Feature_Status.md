# Feature Status — four-state contract (post-`v0.1.24` snapshot, 2026-12-17)

Snapshot basis: branch `feat/telemetry-events-oi048-reverify` @ `a72ea46` plus OI-070 fix committed as `aa7295d` (device evidence 2026-12-20). `buildozer.spec` remains `version = 0.1.24`; this package is a post-`v0.1.24` working-tree snapshot, not a tagged release.

Statuses are deliberately distinct:

- **Implemented** — code exists in the inspected source.
- **Verified** — a test against that exact code path passed (tier noted: Static/Unit, CI/Headless, Device, Performance).
- **Partially verified** — some scenarios tested, others not.
- **Planned** — designed but not implemented.

Evidence tiers are never conflated: `KIVY_HEADLESS=1` / mocked-JNI passes prove logic and geometry, not real audio decoding, GPU pacing, IME pixels, or Android background lifecycle.

## Core application

| Feature | Status | Evidence / tier |
|---|---|---|
| Delegating `MusicApp` shell (`main.py`, 514 lines) + `app_core/` coordinators (14 files incl. `early_startup.py`, `sheets.py`) | Implemented + **Headless-Verified** | `app_core/`, `tests/test_app_coordinators.py`, `tests/test_oi059_oi063_wave1.py` (headless); line guardrail enforced by CI |
| Playback state machine, repeat modes (`off`/`all`/`one`), queue, worker generation guard (`OI-023`) | Implemented + **Headless-Verified** + earlier device MediaSession proof | `controllers/player_controller.py`, `services/audio_engine.py`, `tests/test_repeat_modes.py`, `tests/test_playback_worker_cancellation.py`, `tests/test_player_queue_and_offline.py`; `MediaSession` verified on `SM_A176B` (Bluetooth hardware key events mocked) |
| Optimistic favorite with async SQLite + rollback | Implemented + Headless-Verified | `player_controller.py`, DB worker suite |
| WAL single-writer database worker, FK, cross-OS guard, keyset pagination, async reads + idle prewarm (`OI-031`/`OI-032`) | Implemented + **Device-Verified** | `models/db_worker.py`, `models/database.py`; `OI-031` device pass (`15.24/15.17/14.55 ms`, `cold_build=False`), `OI-032` async playlist pass (`15.5 ms` first paint with real local rows); Wave 5b `library_favorites_after_sheet=true` |
| `TrackModel` serialization & safe casts | Implemented + Headless-Verified | unit/fuzz tests (`_safe_int`, `TrackModel.from_dict`); import crash fixed in `a37b0f5` |
| Application lifecycle / session restore (`OI-063`) | Implemented + **Device-Verified** | `app_core/lifecycle.py`; Wave 4 (`aff9b43` / CI `49719845705`) resumed cleanly (`app_on_resume_repaint {'recycled': 78}`, zero black frames); Wave 5b logged `app_on_pause` → `app_on_resume_repaint {'recycled': 66}` |
| Modal sheet lifecycle registry (`OI-062`) | Implemented + **Headless-Verified**; Wave 5b device check passed (KB closure pending) | `app_core/sheets.py`; `test_oi059_oi063_wave1.py` `35/35`; Wave 5b `sheet_back_touch_restored=true`, `library_favorites_after_sheet=true` with screenshots `10_sheet_track_options_open.png` → `10_sheet_track_options_closed.png` → `10_library_favorites_after_sheet.png`. KB row still reads "Pending Wave 5"; see `Review_Handoff.md` evidence mapping |
| Startup black-gap fix (`OI-059`) | Implemented + **Device-Verified** | `app_core/early_startup.py`, `services/android_system_ui.py`, `views/main.kv`; Wave 4 `docs/device_pass/20261216_wave4_verified/00_startup_*.png` + `01_home.png`, zero black gap |
| SDLThread stall watchdog (`a72ea46`) | Implemented + **CI-Verified** (headless) + observed on device | `services/activity_telemetry.py` (`sdl_watchdog main_thread_stall` stack capture), `app_core/lifecycle.py`, `app_core/bootstrap.py`; CI `49750504080` 63/63; Wave 5b captured two pre-`OI-070` stalls (2.62 s, 2.69 s) |
| Recycled-row tap-freeze fix (`OI-070` / DEC-051) | Implemented + **Headless-Verified** + **Device-Evidence (scripted pass, 2026-12-20)** | `views/screens.py` (`screen.walk(restrict=True)`, visited-id + self-parent guards in `_hidden_in_tree`); commit `aa7295d`, CI build `50598954804`. Headless 14/14 + fuzz 1230/1230. Device pass `device_pass_20261220_oi070_postfix`: 38 PNGs, `sheet_back_touch_restored=true`, `library_favorites_after_sheet=true`, 0 FATAL/ANR/Traceback/SDLThread stall/main_thread_stall logcat hits; telemetry-marker gaps only. Desktop manual soak not recorded. |

## Audio and streaming

| Feature | Status | Evidence / tier |
|---|---|---|
| Desktop PCM pipeline (decode → DSP → SDL2/null output) | Implemented + Headless-Verified (desktop) | `tests/test_audio_dsp_pipeline.py` (desktop WAV/MP3/Opus/M4A) |
| 10-band RBJ EQ, reverb, limiter, dual-deck crossfade; Android `AndroidAudioFX` 5-band bridge | Implemented + **Mocked-JNI-Verified** (`OI-034`) + earlier device attachment proof | `tests/test_android_audio_effects.py` `16/16` (mocked JNI + native-handle leak fix); hardware Equalizer previously attached on `SM_A176B` |
| Lazy SciPy with NumPy fallback | Implemented + Headless-Verified | `services/dsp_pipeline.py`; startup benchmark; telemetry suite warms SciPy explicitly |
| Adaptive bitrate + bounded LRU stream/disk cache (`OI-004` DEC-026) | Implemented + CI-Verified + device stream verified | `BufferManager.recommended_bitrate_bps()`, 64-entry `OrderedDict` LRU + `cache/access.json` sidecar |
| Progressive buffering + YouTube extraction resilience (`OI-012`) | Implemented + **Device-Verified** | `v0122_06_yt_spinner_live.png`, `Device_Pass_v0122_app.log` (`tier=android_direct ext=mp4 abr=128` on `SM_A176B`) |
| JioSaavn 320 kbps resolution / DES & Search results | Implemented + **Device-Verified** | `v0122_05_kesariya_search.png`; desktop/CI provider tests |
| Spotify metadata/playlist import inside Library Create Playlist | Implemented + **Device-Verified** | `OI-020` / `DEC-025` verified on `SM_A176B` (`docs/device_pass/20261206_oi020/`) |
| SponsorBlock & AutoEq headphone profiles | Implemented + Partially verified | unit tests; Android `AudioEffect` EQ bridge active; on-device SponsorBlock/AutoEq scenarios not exhaustively tested |
| Paused `AudioEngine._update()` spin + eager-prewarm memory bloat (`OI-068`) | Implemented (Wave 5) + **Headless-Verified**; device re-measure pending | `services/audio_engine.py` unschedules `_update` on pause and suppresses paused `on_time_update`; `start_idle_prewarming()` gated behind `MELODIFY_EAGER_PREWARM=1`; `tests/test_wave5_regressions.py` `8/8`; Wave 5b saved no `metrics.jsonl`/`dumpsys gfxinfo`, so 0-frame / RSS reduction is not re-proven by that pass |
| Listen Together LAN room (`OI-035`) | Implemented + **Loopback-Verified** (`13/13`, socket leak fixed); cross-device LAN open | `tests/test_listen_together_protocol.py`; `services/listen_together_service.py` |

## Network / recommendations & local library

| Feature | Status | Evidence / tier |
|---|---|---|
| Multi-provider router, search filters (Source + AI switch), focus-gated history; async search history | Implemented + **Device-Verified** | `OI-020` (`v0122_05_kesariya_search.png`), filter dialog & Search focus tests; `load_search_history_from_db` moved off UI thread (`5a9e663`) |
| Android SFX/messenger noise exclusion & `Offline Songs` clean sync (`OI-021`) | Implemented + **Device-Verified** | `utils/local_audio_utils.py`, `Device_Pass_v0122_summary.json` (`2` clean tracks `Game_Changer.mp3`, `Over_the_Horizon.m4a`, `0` Pokemon/WhatsApp hits) |
| Dynamic recommendation engine, scoring math & content gate | Implemented + Headless-Verified | 13/13 math/boundary tests, DB read filters, `utils/content_filters.py` |
| Script-aware dynamic text routing (`OI-026`) | Implemented + **Device-Verified** (Latin + Devanagari) / OEM-dependent for exotic scripts | `utils/script_text.py`; `test_font_coverage.py`, `test_oi022_regressions.py`; device passes confirm Devanagari lyrics/titles; HarfBuzz pre-base `ि` shaping caveat remains on SDL2 |

## UI and interaction

| Feature | Status | Evidence / tier |
|---|---|---|
| Lazy screen manager (21 screens), unified startup, GPU gradient shader (`OI-014`/`OI-017`/`OI-019`) | Implemented + **Device-Verified** | `PERFETTO_ANALYSIS_20261206.md` (`home_first_frame=22.758 ms`, `first_tap=6.392 ms`, 60 Hz cadence); `Device_Pass_v0122_summary.json` (`screen_switch_complete` `17.2–44.4 ms` warm) |
| Full-screen synchronized lyrics & mixed-script Devanagari rendering (`OI-012`) | Implemented + **Device-Verified** | `v0122_07_hindi_lyrics_verified.png`; `theme_font_name="Custom"` + bundled `NotoSansDevanagari.ttf` |
| MiniPlayer swipe-down dismissal without reopening Player (`OI-002`) | Implemented + **Device-Verified** | `v0122_02_mini_before_swipe.png` → `v0122_03_mini_after_swipe.png`; Wave 5b `swipe_dismiss_events=["mini_player_dismiss"]`, `04_mini_player_visible.png` → `05_after_swipe_dismiss.png` |
| Library cards, back navigation, Search pill, `PreciseScrollEffect`, RecycleView Up Next | Implemented + **Device-Verified** | Consolidated passes `v0.1.18`–`v0.1.23`; Wave 5b all 4 Home cards observed with `screen_switch_complete`; `OI-058` Up Next queue counts fixed and device-verified (`7a91360`) |
| Flat YouTube metadata / no `Unknown Artist` (`OI-022`) | Implemented + **Device-Verified** | `extract_stream` propagates `artist`/`title`/`duration`; `41_yt_kesariya_search.png` (`Sony Music India`, `7clouds`); `test_oi022_regressions.py` 6/6 |
| Multi-script song titles (Latin/Devanagari/Punjabi/Tamil/Telugu/Bengali/Gujarati/Kannada/Malayalam/Arabic/CJK) (`OI-022`/`OI-026`) | Implemented + **Device-Verified** (Latin+Devanagari) / Headless | `app.font_for_text` per-script fallback; `30_home_quick_picks.png`, `41_yt_kesariya_search.png` |
| Instrumental-break markers in synced lyrics (`OI-022`) | Implemented + **Device-Verified** | `MDIcon(icon="music-note")` in `prepare_synced_lyric_rows`; `36_guzarish_search_deva.png`, `37_current_before_seek.png` |
| Duration-aware LRCLIB scoring, no ~20 s lyric drift (`OI-022`) | Implemented + **Device-Verified** | `_candidate_score` + stale-cache duration check; seek sync `37_current_before_seek.png` (`01:52`) → `38_lyrics_seeked_mid_playing.png` (`02:36`) |
| Frame-1 Home skeleton parity / no stacked silhouette (`OI-022`) | Implemented + **Device-Verified** | `00_warm_06.png` → `02_home_warm_settled.png`; opaque `canvas.before` + bottom flex spacer |
| Zero-jank screen transitions (`OI-029` / DEC-031) | Implemented + **Device-Verified** (Perfetto before/after) | `docs/performance/PERFETTO_ANALYSIS_20261210_OI029.md`, `FULL_SCREEN_TRANSITION_REPORT_20261210.md`, `raw_new_20261210_full_matrix.json`; `NoTransition` kept installed |
| Clean default Player/Lyrics gradient — AnimatedBackground off by default (`OI-028`) | Implemented + **Device-Verified** | `tests/test_animated_bg_default.py` `5/5`; clean gradient screenshots; `8d82512`/`b1d5f01` |
| Material-icon presplash (`OI-030` / DEC-032) | Implemented + **Device-Verified** | `assets/presplash.png`, `tools/generate_presplash.py`, `tests/test_presplash_asset.py`, `docs/device_pass/oi030_presplash/` |
| Search pill geometry + state layer (`OI-060`) | Implemented + **Device-Verified** (Wave 4; Wave 5b search screenshots) | `views/screens/search.kv`, `test_oi059_oi063_wave1.py`, `20261216_wave4_search_ime_clean/03_search_ime_typed.png`; Wave 5b `06_search_*.png` |
| Decoupled/split status & navigation bars (`OI-061`) | Implemented + **Partially Device-Verified** | Non-IME split bars verified on Wave 4 (`02_nav_*.png`, `03_*.png`, `04_player_playing.png`); IME top-band fix moved to `OI-067` (see below) |
| IME top band + hint overlap (`OI-067`) | Implemented (Wave 5) + **Headless-Verified**; Wave 5b pre-`OI-070` evidence captured, KB closure pending | `SystemUiBridge.applyNow` `SOFT_INPUT_ADJUST_NOTHING` + `decor.invalidate()`, `softinput_mode="below_target"`, hint clearing; `tests/test_wave5_regressions.py` `8/8`. Wave 5b `06_search_focused.png`/`06_search_typed.png` top pixels `(540,10..110)` are `#FAFAFA` with `ime.is_active=true` and `DummyEdit` focus in telemetry; Wave 5b APK predates `OI-070` and had 2 stalls, so explicit visual sign-off remains open in KB |
| Idle animation spin gating (`OI-066`) | Implemented + **Device-Partially-Verified** | `MarqueeLabel`/`ShimmerLoading`/`YouTubeLoadingCircle` gated by effective visibility; Wave 4 `0` frames after `cleanup_player()` → `mali 0.0%`; paused `AudioEngine._update` spin handled in `OI-068` (re-measure pending); Wave 5 live hunt round 0 recorded `gfxinfo_jank=12` on Home |
| M3 ripple residue + `SleeveFanWidget` lag + UI-thread state capture (`OI-069`) | Implemented (Wave 5) + **Headless-Verified**; Wave 5b evidence captured, device re-measure pending | `app_core/navigation_coordinator.py`, `views/components.py`, `utils/interaction_state.py` (`M3CommonRipple` reset), `_UiRunnable` `runOnUiThread` in `services/android_system_state.py`; Wave 5b probe logs include `bar_policy` on non-periodic triggers |

## Android platform & tooling

| Feature | Status | Evidence / tier |
|---|---|---|
| `MusicPlayback` ForegroundService, `MediaStyle` 5-action notification, `MediaSession` (`KivyMusicSession`) | Implemented + **Device-Verified** | `Device_Pass_v0122_summary.json` (`PlaybackService` notification `id=4109`, `actions=5`, `media_session_active=true`, `confirmed=True`); foreground service swipe-recents teardown fixed (`OI-027`, `DEC-035`) and device-verified on `SM_A176B` |
| Native bridge hardening (`SystemUiBridge` + `MediaSessionBridge`) | Implemented + **Device-Verified** for verified scenarios / headless tests | `android_src/org/shivam/music/SystemUiBridge.java` (split bars, cutout/inset measurement, `jint` overflow fix, `SOFT_INPUT_ADJUST_NOTHING`), `MediaSessionBridge.java`; mocked-JNI suites in CI |
| Perfetto trace capture (`MELODIFY_PERFETTO=1`) | Implemented + **Device-Verified** | `PERFETTO_ANALYSIS_20261206.md` (`84,544` slices on `SM_A176B`), `PERFETTO_ANALYSIS_20261210_OI029.md` |
| Scoped storage / MediaStore API 29+/33+ (`android.allow_backup = False`) + `content://` playback (`OI-023`) | Implemented + **Device-Verified** (`_data` scan) / **Mocked-Verified** (`content://` stream resolution; device pass pending) | `utils/local_audio_utils.py`, `services/audio_engine.py`, `tests/test_mediastore_uri_playback.py` `3/3`, `Device_Pass_v0122_summary.json` |
| Unicode multilingual track matching (`OI-023`/`OI-024`) | Implemented + **Headless & Hypothesis/mutmut-Verified** | `utils/text_normalization.py`, `tests/test_unicode_provider_matching.py` (`35/35 mutmut` killed), `tests/test_hypothesis_properties.py` |
| Two-plane telemetry: structured activity events + platform/Android state capture (`OI-064` / DEC-048) | Implemented + **Headless-Verified**; Wave 5b probes captured, KB closure pending | `services/activity_telemetry.py`, `services/platform_log_bridge.py`, `services/android_system_state.py`, `tools/android_dumpsys.py`, `tools/system_state_probe.py`; Wave 5b `platform.jsonl` shows real `bar_policy`/`window_focus`/`ime` on non-periodic triggers (`bar_policy_change`, `lifecycle_app_start`, `inset_change`), periodic snapshots intentionally `{"skipped":"periodic_no_ui"}` |
| Continuous deterministic BugHunter (`OI-065`) | Implemented + **Device-Benchmarked** (not a clean hunt) | `tools/continuous_bug_hunter.py` (6 detectors), `tests/test_oi064_oi065_telemetry_hunter.py` `23/23`; Wave 4 hunt surfaced 7 findings accurately; Wave 5 live hunt (`hunt_20261216_132756`) reported 3 findings (0 critical, 1 major `gfxinfo_jank=12`, 2 minor nav-left contrast 2.73 & 4 px search-pill asymmetry), bar-decoupling 0 failures, 0 touch/ANR/stalls/black frames, glyph audit 0/53 missing |
| QA automation (`ruff`, Hypothesis, pytest, 63-suite parallel runner, 6 mutmut shards covering 59 modules) | Implemented + **CI-Verified** | `pyproject.toml`, `.github/workflows/test.yml`, 6 `.github/workflows/mutation-*.yml`, `tools/run_mutmut_shard.py`, `tests/test_mutmut_shards.py`, `tests/test_kb_sync.py`; CI run [`49750504080`](https://github.com/ShivamKR12/Melodify/actions/runs/49750504080) on `a72ea46` passed **63/63 suites** (54.24 s, workers=4, Python 3.11.18), `ruff` clean; capability registry check (`tools/check_capabilities.py`) PASS |

## Verification snapshot (2026-12-17)

- **Local targeted:** `ruff check .` PASS; `tests/test_screen_touch_fallback.py` 14/14; `tests/test_fuzz_property_based.py` 1,230/1,230; `tools/kb_sync.py check-rules` OK; `tools/check_capabilities.py` PASS. Transcript: `04_Test_Results/Test_Execution_2026-12-17_targeted.txt`.
- **CI on committed `a72ea46`:** Test CI `49750504080` 63/63 PASS; Build APK `49750495845` PASS (`31,885,304` bytes, SHA-256 `D5A4B6104E1C0EF12E7687F7D67A568841394F6DA0906C78AD767AB05CF03936`). The uncommitted `OI-070` fix and its updated tests/KB are **not** in that CI run or APK.
- **Device on `SM_A176B`:** Wave 5b (APK `a72ea46`, 2026-12-16) passed 10/10 device-pass checks but logged 2 `main_thread_stall` events (2.62 s, 2.69 s pre-`OI-070`), saved no `metrics.jsonl`/`dumpsys gfxinfo`, and cannot prove the uncommitted fix. Wave 5 live hunt recorded 3 findings (1 major, 2 minor). See `04_Test_Results/Device_Test_Results.md` and `06_Runtime_Evidence/device_pass_20261216_wave5b/`.
