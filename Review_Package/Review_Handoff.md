# Melodify — Review handoff

**Updated:** 2026-12-07 | **Target version:** `0.1.23` (`shivam/consolidated-device-pass`; releasing `v0.1.23` to `main`)
**Last device-tested device:** Samsung Galaxy A17 5G (`SM_A176B`, `RZCY91AQGKW`, Android 16 / SDK 37, arm64-v8a, Mali-G68, 1080×2340).
**CI & Releases:** Automated Test CI (`.github/workflows/test.yml`) + Android APK & Release pipeline (`.github/workflows/build.yml`, backfilled `v0.1.3`–`v0.1.21` Latest, `v0.1.22` live, releasing `v0.1.23`).

This package is for a **debug-stage** app. Canonical identity is **Melodify**,
package `org.shivam.music.melodify`, artifact `melodify-<version>-arm64-v8a-debug.apk`.
The `02_Source_Code/KivyMusicApp/` folder is kept as a pre-rename snapshot; live source history lives in `docs/kb/`.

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

## Verification by tier (GEMINI.md §20–§25)

| Tier | Status | Evidence |
|---|---|---|
| Unit & Fuzzing | **Verified** | `04_Test_Results/Test_Execution_2026-12-06.txt` (`1,230/1,230` boundary fuzz vectors pass; `18/18` mutants killed `100.0%` in `21.78s`) |
| Integration / Headless | **Verified** | Windows local run: `40/42` pass in `236.60s` (`test_audio_dsp_pipeline.py` passes standalone `DSP_EXIT=0`; `test_multi_source_providers.py` `test_07_youtube_provider_search` fails on Windows local MITM proxy TLS `OI-005` only). GitHub Actions Linux CI green on `a3cd875` (`47687003361`) and verified post-`v0.1.22` |
| Physical Device (`SM_A176B`) | **Verified ✅** | `04_Test_Results/Device_Pass_v0122_summary.json`, `Device_Pass_v0122_app.log`, and `06_Runtime_Evidence/Screenshots/v0122_01_home_clean.png`..`v0122_07_hindi_lyrics_verified.png`: clean `Offline Songs` (`2` tracks `Game_Changer.mp3`, `Over_the_Horizon.m4a`, `0` SFX/WhatsApp), live YouTube `android_direct` streaming + `YouTubeLoadingCircle` buffering spinner, crisp Devanagari Hindi lyrics (`Kesariya` + `Guzarish (गुज़ारिश)`), swipe-down mini-player dismiss, active `KivyMusicSession` + `MediaStyle` 5-action notification + `AndroidAudioFX` 5 bands, `0` logcat fatal errors |
| Performance Telemetry | **Desktop + Device Perfetto ✅** | `05_Performance/UI_INTERACTIONS_20261206_post_oi020.md` (`tab_switch_search=20.88ms`, `tab_switch_library=25.53ms`), `05_Performance/PERFETTO_ANALYSIS_20261206.md` (`home_first_frame=22.758ms`, `first_tap=6.392ms`, 60Hz cadence, 84,544 slices), and in-app `SM_A176B` `screen_switch_complete` timings (`home->search 122.93ms` / `30.95ms` warm, `search->library 44.43ms`, `search->home 19.57ms`, `home->player 17.23ms`, `player->lyrics 542.12ms` cold) |

## Remaining open items (honest ledger)

- **Windows host proxy quirk (`OI-005`):** local Windows MITM proxy rejects direct YouTube TLS inside `test_07_youtube_provider_search`; Linux CI passes without it.
- **Active navigation jank follow-up:** `melodify_final_0.1.20.perfetto-trace` saw 109 jank-count increments across an 18s multi-`FadeTransition` session (`05_Performance/PERFETTO_ANALYSIS_20261206.md`).
- **Search programmatic fill hint overlap & Android progressive packet streaming** (documented in `01_Project_Overview/Known_Issues.md`).
- **Archive:** this refresh is packaged as `Melodify_Review_Package_20261207.zip`; the prior `Melodify_Review_Package.zip` (v0.1.22) is kept for history.

## Environments

- Windows 11, Python 3.13.3, Kivy 2.3.1, KivyMD 2.0.0, ffpyplayer 4.5.4, SDL2/GLEW/Angle.
- CI: ubuntu-22.04, Python 3.11, Temurin JDK 17, Buildozer 1.5.0, API 33 / min 21 / NDK API 21.
- Device: Samsung `SM_A176B`, Android 16 (SDK 37), arm64-v8a, Mali-G68, 1080×2340 @450 dpi.
