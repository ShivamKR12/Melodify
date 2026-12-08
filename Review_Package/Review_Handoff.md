# Melodify — Review handoff

**Updated:** 2026-12-08 | **Target version:** `0.1.24` (`main`; merged from `shivam/consolidated-device-pass`)
**Last device-tested device:** Samsung Galaxy A17 5G (`SM_A176B`, `RZCY91AQGKW`, Android 16 / SDK 37, arm64-v8a, Mali-G68, 1080×2340).
**CI & Releases:** Automated Test CI (`.github/workflows/test.yml`), Full-App `mutmut` AST Mutation Audit (`.github/workflows/mutation.yml`), and Android APK & Release pipeline (`.github/workflows/build.yml`; `v0.1.23` live, `v0.1.24` branch APK built in `47893080047`).

This package is for a **debug-stage** app. Canonical identity is **Melodify**,
package `org.shivam.music.melodify`, artifact `melodify-<version>-arm64-v8a-debug.apk`.
The `02_Source_Code/KivyMusicApp/` folder name is preserved for archive path continuity, while its contents match the live `main` source tree, tests (`50+` files), `pyproject.toml`, and `.github/workflows/`. Live engineering history is in `docs/kb/`.

## What changed since `v0.1.16` (`eae63f6`)

- **Consolidated UI, touch, navigation & startup fixes (`OI-001`, `OI-002`, `OI-009`, `OI-012`, `OI-014`, `OI-017`, `OI-019`):**
  - Fixed `dispatch_recycled_row_tap()` signature and parent-local coordinate space; collapsed hidden overlays (`disabled: True`, `height: 0`).
  - Unified Light-theme startup (`assets/presplash.png` `#FAFAFC` -> `home`), lazy `.kv` loading (`LazyScreenManager`), `RenderContext` GLSL gradient shader (`AnimatedBackground`), background `refresh_library_data()`, cached shimmer textures, and `MarqueeLabel` / `TrackListItem` layout tuning.
  - Fixed `MiniPlayerCard.on_touch_up()` across both Kivy dispatch passes (`grab_current` + widget tree) so swipe-down hides the mini player, pauses playback, and stays cleanly on Home without reopening `PlayerScreen` (`OI-002`).
  - Fixed Hindi Devanagari tofu in KivyMD 2.0 labels (`theme_font_name='Custom'` in `lyrics_coordinator.py`, `TrackListItem`, `QueueListItem`, `MarqueeLabel`) and prioritized bundled dual-script `fonts/NotoSansDevanagari.ttf` on Android (`a3cd875`).
- **Offline audio hygiene & Cross-OS DB isolation (`OI-020`, `OI-021`, `DEC-025`, `DEC-027`):**
  - Set `android.allow_backup = False`, added `prune_foreign_os_local_tracks()`, and added `is_excluded_local_audio()` filtering `/android/media/`, `/whatsapp/`, `/telegram/`, `/ringtones/`, `/notifications/`, `/alarms/`, `/recordings/`, WhatsApp `AUD/PTT-*-WA*` voice notes, and `<10s` SFX while keeping curated music first in Home `Quick picks`.
  - Moved Spotify import into Library's Create Playlist dialog, focus-gated Search recent history, and replaced Search's source chips + Spotify icon with an extensible Search Filter dialog (`All Sources`, `JioSaavn`, `YouTube`, `Include AI content`).
- **OI-004 (`DEC-026`) long-horizon responsiveness:**
  - EWMA `BufferManager.recommended_bitrate_bps()` wired into `AudioEngine` / `YouTubeExtractor`; 64-entry `OrderedDict` stream LRU + `cache/access.json` LRU eviction; `(added_at, video_id)` keyset pagination; and debug-gated `MELODIFY_PERFETTO=1` `android.os.Trace` markers.
- **Test & KB automation (`OI-018`):**
  - Expanded headless battery to 42 suites (`--workers 4 --all`, per-worker isolated `MELODIFY_DB_PATH`, 1,230 fuzz vectors, 18/18 semantic mutation suite `100.0%`), living Knowledge Base (`docs/kb/`), and `.github/workflows/test.yml` Linux CI.

## Post-`v0.1.22` follow-up — OI-022 / DEC-028 (2026-12-07)

Three commits landed after the v0.1.22 review refresh (`3563287`, `84bc7e2`, `0774892`):
1. Flat YouTube metadata no longer shows `Unknown Artist`; `extract_stream` artist/title/duration propagate into `active_track` and SQLite.
2. Song-title tofu fixed with `app.font_for_text` per-script fallback (Punjabi/Tamil/Telugu/Bengali/Gujarati/Kannada/Malayalam/Arabic/CJK) on `QuickPicksItem`, `HomeTrackCard`, `ArtistAlbumCard`, `TrackListItem`, `QueueListItem`.
3. Instrumental breaks render as `MDIcon(icon="music-note")` in synced lyrics; ~20 s Kesariya drift fixed via duration-aware LRCLIB scoring; frame-1 Home flash replaced by a matched 4-row QuickPicks skeleton + post-layout reveal; `MDListItem` leading layout forced on init.

Evidence: `test_oi022_regressions.py` 6/6, `18/18` mutants killed, Linux Test CI `47858389652` & Build APK `47858393625` GREEN, and full live hardware verification on `SM_A176B` (`06_Runtime_Evidence/device_pass_20261207_oi022_final/`): `00_warm_06.png` -> `02_home_warm_settled.png` (opaque top-pinned 4×2 Home skeleton), `41_yt_kesariya_search.png` (`Sony Music India`, `7clouds`, zero `Unknown Artist`, zero `TrackListItem` thumbnail overlap), `37_current_before_seek.png` (`01:52`) -> `38_lyrics_seeked_mid_playing.png` (`02:36`) (immediate synced Devanagari lyrics & `MDIcon(icon="music-note")` instrumental markers), `FINAL_LOGCAT_ERRORS=0`. **OI-022 is Device-Verified ✅ (`v0.1.23`)**.

## Post-`v0.1.23` updates — OI-023 (`5bedec4`) & OI-024 (`285266d`, `v0.1.24`, 2026-12-08)

- **OI-023 / DEC-029:** Fixed repeat `"off"` end-of-queue stop and `"all"` track-end advance (`controllers/player_controller.py`), MediaStore `content://` fallback & `ContentResolver.openInputStream` playback (`utils/local_audio_utils.py`, `services/audio_engine.py`), monotonic `_request_generation` guard, and opt-in `127.0.0.1` HTTP telemetry (`telemetry_http_enabled = False`) with `Authorization: Bearer` support.
- **OI-024 / DEC-030 (Enterprise QA Layer 2, hard limits removed):**
  - Added `ruff` static analysis gate ([pyproject.toml](file:///C:/Users/Shivam/Desktop/Melodify/pyproject.toml)) and fixed `8` genuine `F821` undefined-name crashes (`playlist_options_coordinator.py`, `search_coordinator.py`, `local_audio_utils.py`) plus `B` lint issues.
  - Added unbounded `hypothesis` (`6.170.32`) property-based & `RuleBasedStateMachine` fuzzing across all 7 app layers (`tests/test_hypothesis_properties.py`) — uncovered & fixed `normalize_text` NFKC idempotency on `'U¨'`, `is_podcast_item` + `TrackModel._safe_int` `inf` `OverflowError`, `redact_sensitive_text` `Bearer` header leak, and `PlayerController.seek` negative clamping.
  - Removed single-file and 2-test-file limits on `mutmut` (`3.10.0`): `[tool.mutmut]` covers all 53 modules across `app_core`, `controllers`, `models`, `services`, `utils`, `views` (`18,800+` AST mutants via `.github/workflows/mutation.yml`), fixed `ActivityTelemetry.stop()` Window unbind/`touch.ud` leak caught by multi-pass `pytest`, and expanded `run_mutation_tests.py` (`18 -> 24` mutants, `24/24` killed).
  - Split deterministic offline provider contract tests (`tests/test_provider_contracts.py`) from opt-in live smoke tests (`MELODIFY_LIVE_PROVIDER_TESTS=1` in `tests/test_multi_source_providers.py`).

## Verification by tier (GEMINI.md §20–§25)

| Tier | Status | Evidence |
|---|---|---|
| Static, Fuzz & Mutation | **Verified** | `ruff check` (`0` errors); `tests/test_hypothesis_properties.py` (`15/15` properties + stateful machine OK); `tests/test_fuzz_property_based.py` (`1,230/1,230` vectors); `tests/run_mutation_tests.py` (`24/24` killed `100.0%` in `51.22s`); `mutmut` configured across all 53 files (`.github/workflows/mutation.yml`) |
| Integration / Headless | **Verified** | Windows local (`04_Test_Results/Test_Execution_2026-12-08_OI024.txt`): `pytest tests/` exit `0` (`9` opt-in live skipped), `run_all_tests.py --workers 4 --all` `49/50` (`KB Auto-Sync` CRLF-only archive mismatch on Windows). GitHub Actions Linux CI `47993548833` on `285266d`: **PASSED in `1m55s`** |
| Physical Device (`SM_A176B`) | **v0.1.23 Verified ✅ / v0.1.24 Pending** | `04_Test_Results/Device_Test_Results.md`, `Device_Pass_v0122_summary.json`, `06_Runtime_Evidence/device_pass_20261207_oi022_final/` (`FINAL_LOGCAT_ERRORS=0`); `v0.1.24` (`OI-023`/`OI-024`) hardware pass pending phone USB reconnection |
| Performance Telemetry | **Desktop + Device Perfetto ✅** | `05_Performance/UI_INTERACTIONS_20261206_post_oi020.md` (`tab_switch_search=20.88ms`, `tab_switch_library=25.53ms`), `05_Performance/PERFETTO_ANALYSIS_20261206.md` (`home_first_frame=22.758ms`, `first_tap=6.392ms`, 60Hz cadence, 84,544 slices), and in-app `SM_A176B` `screen_switch_complete` timings (`home->search 122.93ms` / `30.95ms` warm, `search->library 44.43ms`, `search->home 19.57ms`, `home->player 17.23ms`, `player->lyrics 542.12ms` cold) |

## Remaining open items (honest ledger)

- **Physical device verification of `OI-023` / `v0.1.24`:** `content://` MediaStore URI playback, Repeat Off/All/One hardware cycle, and default `telemetry_http` OFF check remain **Mocked/CI-Verified** pending `SM_A176B` reconnection.
- **Full-app `mutmut` Linux CI report:** `.github/workflows/mutation.yml` is merged to `main` to run unbounded AST mutation across all 53 files on `ubuntu-22.04` (`fork`).
- **Windows host proxy quirk (`OI-005`):** local Windows MITM proxy rejects opt-in live `test_07_youtube_provider_search` (`MELODIFY_LIVE_PROVIDER_TESTS=1`); offline contracts always run (`test_provider_contracts.py` 5/5).
- **Active navigation jank follow-up:** `melodify_final_0.1.20.perfetto-trace` saw 109 jank-count increments across an 18s multi-`FadeTransition` session (`05_Performance/PERFETTO_ANALYSIS_20261206.md`).
- **Search programmatic fill hint overlap & Android progressive packet streaming** (documented in `01_Project_Overview/Known_Issues.md`).
- **Archive:** Current `v0.1.24` package is archived as `Melodify_Review_Package_v0.1.24_20261208.zip`. GitHub Release `v0.1.23` (`47870994146`, `31.74 MB` APK) is latest tagged release; `v0.1.24` branch APK built cleanly in `47893080047`.

## Environments

- Windows 11, Python 3.13.3, Kivy 2.3.1, KivyMD 2.0.0, ffpyplayer 4.5.4, SDL2/GLEW/Angle.
- CI: ubuntu-22.04, Python 3.11, Temurin JDK 17, Buildozer 1.5.0, API 33 / min 21 / NDK API 21.
- Device: Samsung `SM_A176B`, Android 16 (SDK 37), arm64-v8a, Mali-G68, 1080×2340 @450 dpi.
