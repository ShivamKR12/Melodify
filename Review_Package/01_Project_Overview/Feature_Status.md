# Feature Status — four-state contract

Statuses are deliberately distinct:

- **Implemented** — code exists in the inspected source.
- **Verified** — a test against that exact code path passed (tier noted).
- **Partially verified** — some scenarios tested, others not.
- **Planned** — designed but not implemented.

## Core application

| Feature | Status | Evidence / tier |
|---|---|---|
| Unified activity/trace/metric telemetry + localhost/opt-in HTTP sharing (`OI-023`) | Implemented + **Headless-Verified** (privacy defaults) / **Device-Verified ✅** (telemetry events) | `services/activity_telemetry.py`, `services/telemetry_http.py`, `tests/test_telemetry_privacy.py` (`3/3`), `Device_Pass_v0122_summary.json`; `telemetry_http_enabled` defaults `False`, binds `127.0.0.1`, lazy toggle, Bearer + token auth |
| Delegating `MusicApp` shell + 11 coordinators | Implemented + Verified | `app_core/`, `tests/test_app_coordinators.py` (headless) |
| Playback state machine, repeat modes (`off`/`all`/`one`), queue, worker generation guard (`OI-023`) | Implemented + **Headless-Verified ✅** | `controllers/player_controller.py`, `services/audio_engine.py`, `tests/test_repeat_modes.py` (`5/5`), `tests/test_playback_worker_cancellation.py` (`2/2`), `tests/test_player_queue_and_offline.py` (`format_duration`); `MediaSession` verified on `SM_A176B`, Bluetooth hardware key events mocked |
| Optimistic favorite with async SQLite + rollback | Implemented + Verified | `player_controller.py`, DB worker suite (headless) |
| WAL single-writer database worker, FK, cross-OS guard, keyset pagination | Implemented + **Device-Verified ✅** | `models/db_worker.py`, `models/database.py` (`prune_foreign_os_local_tracks`, `get_tracks_page`, `clean_and_resync_offline_tracks`); verified on `SM_A176B` WAL DB |
| `TrackModel` serialization & safe casts | Implemented + Verified | unit/fuzz tests (`_safe_int`, `TrackModel.from_dict`) |
| Application lifecycle / session restore | Implemented + Partially verified | `app_core/lifecycle.py`; mocked JNI tests passed |

## Audio and streaming

| Feature | Status | Evidence / tier |
|---|---|---|
| Desktop PCM pipeline (decode → DSP → SDL2/null output) | Implemented + Verified | `test_audio_dsp_pipeline.py` (desktop WAV/MP3/Opus/M4A) |
| 10-band RBJ EQ, reverb, limiter, dual-deck crossfade | Implemented + Verified | DSP unit/integration tests; Android `AndroidAudioFX` 5-band Equalizer attached cleanly (`session 14553`/`14593`/`14713` on `SM_A176B`) |
| Lazy SciPy with NumPy fallback | Implemented + Verified | `services/dsp_pipeline.py`; startup benchmark; CPU telemetry |
| Adaptive bitrate + bounded LRU stream/disk cache (`OI-004` DEC-026) | Implemented + **Headless/CI-Verified** + device stream verified | `BufferManager.recommended_bitrate_bps()`, 64-entry `OrderedDict` LRU + `cache/access.json` sidecar |
| Progressive buffering + YouTube extraction resilience (`OI-012`) | Implemented + **Device-Verified ✅** | `v0122_06_yt_spinner_live.png`, `Device_Pass_v0122_app.log` (`tier=android_direct ext=mp4 abr=128` for `BddP6PYo2gs`, `mrV8kK5t0V8`, `diMGbW6ZnvY`, `zPu4GRmT-Ks`) |
| JioSaavn 320 kbps resolution / DES & Search results | Implemented + **Device-Verified ✅** | `v0122_05_kesariya_search.png` on `SM_A176B`; desktop/CI provider tests |
| Spotify metadata/playlist import inside Library Create Playlist | Implemented + **Device-Verified ✅** | `OI-020` / `DEC-025` verified on `SM_A176B` (`docs/device_pass/20261206_oi020/`) |
| SponsorBlock & AutoEq headphone profiles | Implemented + Partially verified | unit tests; Android `AudioEffect` EQ hardware bridge active |

## Network / recommendations & local library

| Feature | Status | Evidence / tier |
|---|---|---|
| Multi-provider router, search filters (Source + AI switch), focus-gated history | Implemented + **Device-Verified ✅** | `OI-020` (`v0122_05_kesariya_search.png`), filter dialog & Search focus tests |
| Android SFX/messenger noise exclusion & `Offline Songs` clean sync (`OI-021`) | Implemented + **Device-Verified ✅** | `utils/local_audio_utils.py`, `Device_Pass_v0122_summary.json` (`2` clean tracks `Game_Changer.mp3`, `Over_the_Horizon.m4a`, `0` Pokemon/WhatsApp hits, `v0122_01_home_clean.png`, `v0122_04_library_downloaded.png`) |
| Dynamic recommendation engine, scoring math & content gate | Implemented + Verified | 13/13 math/boundary tests, DB read filters |

## UI and interaction

| Feature | Status | Evidence / tier |
|---|---|---|
| Lazy screen manager (21 screens), unified startup, GPU gradient shader (`OI-014`/`OI-017`/`OI-019`) | Implemented + **Device-Verified ✅** | `PERFETTO_ANALYSIS_20261206.md` (`home_first_frame=22.758ms`, `first_tap=6.392ms`, 60Hz cadence); `Device_Pass_v0122_summary.json` (`screen_switch_complete`: `17.2–44.4ms` warm) |
| Full-screen synchronized lyrics & mixed-script Devanagari rendering (`OI-012`) | Implemented + **Device-Verified ✅** | `v0122_07_hindi_lyrics_verified.png` (`Kesariya` Devanagari + Latin cleanly rendered via `theme_font_name="Custom"` + bundled `NotoSansDevanagari.ttf`), `v0122_04_library_downloaded.png` (`Guzarish (गुज़ारिश)`) |
| MiniPlayer swipe-down dismissal without reopening Player (`OI-002`) | Implemented + **Device-Verified ✅** | `v0122_02_mini_before_swipe.png` -> `v0122_03_mini_after_swipe.png` on `SM_A176B`, plus two-pass `grab_current` test in `test_mini_player_startup_and_swipe_dismiss.py` |
| Library cards, back navigation, Search pill, PreciseScrollEffect, RecycleView Up Next | Implemented + **Device-Verified ✅** | Consolidated passes `v0.1.18`–`v0.1.22` on `RZCY91AQGKW`, zero `logcat` fatal errors |
| Flat YouTube metadata / no `Unknown Artist` (`OI-022`) | Implemented + **Device-Verified ✅** | `extract_stream` propagates `artist`/`title`/`duration` into `active_track` & SQLite; `41_yt_kesariya_search.png` (`Sony Music India`, `7clouds`); `test_oi022_regressions.py` 6/6 |
| Multi-script song titles (Latin/Devanagari/Punjabi/Tamil/Telugu/Bengali/Gujarati/Kannada/Malayalam/Arabic/CJK) (`OI-022`) | Implemented + **Device-Verified ✅** (Latin+Devanagari) / Headless | `app.font_for_text` per-script fallback; `30_home_quick_picks.png`, `37_current_before_seek.png`, `41_yt_kesariya_search.png` |
| Instrumental-break markers in synced lyrics (`OI-022`) | Implemented + **Device-Verified ✅** | `MDIcon(icon="music-note")` in `prepare_synced_lyric_rows` / `LyricsCoordinator`; verified in `36_guzarish_search_deva.png`, `37_current_before_seek.png` |
| Duration-aware LRCLIB scoring, no ~20 s lyric drift (`OI-022`) | Implemented + **Device-Verified ✅** | `_candidate_score` + stale-cache duration check; removed `<2.0s` drift clamp in non-PCM `_update()`; seek sync `37_current_before_seek.png` (`01:52`) -> `38_lyrics_seeked_mid_playing.png` (`02:36`) |
| Frame-1 Home skeleton parity / no stacked silhouette (`OI-022`) | Implemented + **Device-Verified ✅** | 4-row QuickPicks skeleton `pos_hint` parity + opaque `canvas.before` + bottom flex spacer + post-layout reveal + `TrackListItem` `do_layout()`; `00_warm_06.png` -> `02_home_warm_settled.png` |

## Android platform

| Feature | Status | Evidence / tier |
|---|---|---|
| `MusicPlayback` ForegroundService, `MediaStyle` 5-action notification, `MediaSession` (`KivyMusicSession`) | Implemented + **Device-Verified ✅** | `Device_Pass_v0122_summary.json` (`PlaybackService` notification `id=4109`, `actions=5`, `media_session_active=true`, `confirmed=True`) |
| Perfetto trace capture (`MELODIFY_PERFETTO=1`) | Implemented + **Device-Verified ✅** | `05_Performance/PERFETTO_ANALYSIS_20261206.md` (`84,544` slices on `SM_A176B`) |
| Scoped storage / MediaStore API 29+/33+ (`android.allow_backup = False`) + `content://` playback (`OI-023`) | Implemented + **Device-Verified ✅** (`_data` scan) / **Mocked-Verified** (`content://` stream resolution; device pass pending) | `utils/local_audio_utils.py`, `services/audio_engine.py`, `tests/test_mediastore_uri_playback.py` (`3/3`), `Device_Pass_v0122_summary.json`, `logcat=0` errors |
| Unicode multilingual track matching (`OI-023`/`OI-024`) | Implemented + **Headless & Hypothesis/mutmut-Verified ✅** | `utils/text_normalization.py` (`titles_match`, NFKC idempotency fixed on `'U¨'`), `tests/test_unicode_provider_matching.py` (`35/35 mutmut` killed), `tests/test_hypothesis_properties.py` |
| QA automation (`ruff`, `hypothesis`, `mutmut`, 50-suite runner, 24 regression mutants) (`OI-024`) | Implemented + **CI-Verified ✅** | `pyproject.toml`, `.github/workflows/test.yml` (`47993548833` green `1m55s`), `.github/workflows/mutation.yml` (all 53 modules across 6 packages), `tests/test_provider_contracts.py` (`5/5` offline) |
