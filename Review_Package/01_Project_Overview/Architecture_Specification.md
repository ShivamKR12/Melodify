# Melodify — Architecture Specification (`v0.1.23`, 2026-12-07)

This is an **update** to the project's existing engineering contract (`GEMINI.md` and `AGENTS.md` at repository root), complemented by the Living Knowledge Base (`docs/kb/`, snapshot in `01_Project_Overview/kb/`). It separates what is designed, what exists in source, and what has actually been verified across all 4 tiers. Status vocabulary is defined in `Feature_Status.md`.

## 1. Scope and intent

Melodify (formerly `KivyMusicApp`, package `org.shivam.music.melodify`) is a Kivy/KivyMD 2.0 mobile-first music player (360×640 dp reference viewport) that streams real audio from YouTube/JioSaavn, imports Spotify playlists/metadata and local audio files, and exposes synchronized multi-script lyrics, dynamic recommendations, EQ/DSP, telemetry, and Android MediaSession controls. SimpMusic (`D:\SimpMusic`) is the UI/UX baseline. No mock content is allowed on production screens (`GEMINI.md` §12).

## 2. Layered structure (actual source)

| Layer | Files | Responsibility |
|---|---|---|
| Shell | `main.py` (526 lines) | `MusicApp(MDApp)` properties, KV loading, thin delegating entry points only |
| Coordinators | `app_core/*.py` | bootstrap, state hydration, service container, lifecycle, navigation, settings, playback UI, lyrics, catalog, playlist options, search |
| Controllers | `controllers/player_controller.py` | playback state machine, queue order, optimistic favorite, repeat/shuffle |
| Audio | `services/audio_engine.py`, `decoder_manager.py`, `dsp_pipeline.py`, `audio_output.py`, `buffer_manager.py`, `android_audio_fx.py`, `android_media_lifecycle.py` | desktop PCM path (decoder → DSP → SDL2/null output), Android SoundAndroidPlayer + native effects, progressive buffering, MediaSession bridge |
| Extraction / providers | `services/music_provider_base.py`, `music_provider_router.py`, `youtube_provider.py`, `jiosaavn_provider.py`, `spotify_provider.py`, `youtube_extractor.py` | real metadata/stream resolution; Spotify is **metadata/import only** |
| Persistence | `models/database.py`, `models/db_worker.py`, `models/track_model.py` | WAL SQLite, single-writer daemon thread, optimistic write-through cache, canonical `TrackModel` |
| Services | `services/lyrics_service.py`, `recommendation_engine.py`, `recommendation_scoring.py`, `autoeq_service.py`, `sponsorblock_service.py`, `listen_together_service.py`, `telemetry_service.py`, `activity_telemetry.py`, `telemetry_http.py`, `logger.py` | LRCLIB lyrics, scoring math, EQ profiles, segment skipping, LAN room, bounded metrics, structured activity/trace events, token-protected LAN export |
| Views | `views/main.kv`, `views/screens/*.kv` (21 screens), `views/components.py`, `views/screens.py` | Material 3 widgets, lazy screen manager, custom scroll/touch widgets |
| Utilities | `utils/theme_utils.py`, `media_utils.py`, `local_audio_utils.py`, `content_filters.py`, `haptics.py`, `motion.py`, `interaction_state.py` | palette extraction, metadata helpers, content quality gate, haptics/pop, state-layer reset |
| Platform bridge | `android_src/.../MediaSessionBridge.java`, `service/main.py`, `buildozer.spec` | foreground service, MediaStyle notification, Now Bar, media buttons |

`views/main.kv` includes 21 screen layouts; `LazyScreenManager` instantiates screens on first visit. The monolith was decomposed in `8038d50` and remains below the 600-line guardrail enforced by `tests/test_app_coordinators.py`.

## 3. Threading and UI invariants

- No graphics calls from worker threads; all thread completions marshal UI changes with `Clock.schedule_once` (`GEMINI.md` §13).
- SQLite mutations go through a dedicated single-writer `DatabaseWorker` with WAL, FK enforcement, `busy_timeout`, and atomic migrations (`models/db_worker.py`).
- Heavy work (metadata fetch, search, artwork, lyrics) runs in daemon threads or the cooperative splash/idle pipeline.
- Touch arbitration is explicit: `DirectionalHorizontalScrollMixin` yields vertical gestures, `EmbeddedRecycleView` delegates to its parent `ScrollView` without manual re-dispatch, `TouchBlockingFabButton` consumes its own touch, and KivyMD state layers are reset on touch-up/off-widget move (`utils/interaction_state.py`).
- `PreciseScrollEffect` (friction 1.0, velocity never retained, no stretch) is installed on every `MDScrollView` to give controllable, non-kinetic scrolling.

## 4. Content quality gate

`utils/content_filters.py` removes tutorial/how-to videos, AI-generated tracks (off by default, toggle `show_ai_songs` in Settings), and compilations/jukeboxes longer than 15 minutes or carrying full-album/non-stop markers. The gate is applied centrally in `models/database.py` read wrappers and in `SearchCoordinator` for local/online results. This reduced the active library from 500 to 331 tracks in the development DB.

## 5. Design decisions and trade-offs

| Decision | Rationale | Cost / unverified aspect |
|---|---|---|
| File-based progressive buffering (`BufferManager`) instead of in-memory ring buffer | Simpler memory profile on low-end devices; atomic `.part` → final promotion | No measured comparison against ring-buffer implementation |
| Lazy `scipy.signal` import with async warm-up | Removed ~2.5 s from cold start (`app_ready` 7,782 → 4,646 ms); DSP uses NumPy fallback until loaded | First DSP chunks before warm-up use slower fallback; not measured on Android |
| WAL single-writer DB worker | Avoids UI stalls and deadlocks from shared-connection locking | Read paths still use thread-local connections; long-session lock behaviour not device-tested |
| Spotify metadata/import only | No Spotify audio licensing; JioSaavn/YouTube resolve actual streams | Search filter chip removed; URL import retained and documented honestly |
| Bundled `fonts/NotoSansDevanagari.ttf` + `app.font_for_text` per-script routing (`OI-012`/`OI-022`) | Covers Latin + Devanagari cleanly in `AppUnicodeFont` and routes Gurmukhi/Tamil/Telugu/Bengali/Gujarati/Kannada/Malayalam/Arabic/CJK to system faces without Pango fallback | Exotic non-Devanagari coverage depends on device OEM fonts |
| Canvas-scale icon pop (`utils/motion.py`) | No layout invalidation or texture regeneration on tap | Measured smooth on `SM_A176B`; per-animation frame profiling pending |
| KivyMD `FadeTransition(0.18)` for tabs, directional slides for drill-down + `LazyScreenManager` + GPU gradient shader (`DEC-023`/`OI-019`) | Meets fast Frame-1 + 60Hz steady rendering; avoids cold `.kv` parse stalls | Perfetto captured 109 jank increments over an 18s multi-transition capture (`OI-004`) |
| Explicit `always_release=True` + state-layer reset on touch end | Fixes stuck highlights when a touch ends off-widget or a sheet grabs it | Desktop hover semantics intentionally sacrificed for touch correctness |
| Cross-OS DB isolation + offline noise gate (`OI-020`/`OI-021`) | `android.allow_backup = False`, `prune_foreign_os_local_tracks()`, `is_excluded_local_audio()` prevent Windows paths and `/Android/media/`/WhatsApp voice notes polluting `Offline Songs` | Verified cleanly on `SM_A176B` (`2` valid offline tracks, `0` excluded) |

## 6. Verification posture

- **Unit & Fuzzing:** `1,230/1,230` deterministic property/boundary fuzz vectors pass; `18/18` semantic mutants killed (`100.0%`).
- **Integration / Headless:** 43-suite parallel runner (`python -X utf8 tests/run_all_tests.py --workers 4 --all`) — `41/43` local Windows (`OI-005` MITM proxy SSL + Windows archive CRLF only) and 100% green in GitHub Actions Linux CI (`47870981503` on `main`).
- **Physical Device (`SM_A176B`, Android 16 / SDK 37):** Verified `v0.1.18` through `v0.1.23` (`OI-001`, `OI-002`, `OI-004`, `OI-008`, `OI-009`, `OI-012`, `OI-014`, `OI-019`, `OI-020`, `OI-021`, `OI-022`), including live `KivyMusicSession`, `AndroidAudioFX`, YouTube streaming, Devanagari lyrics + `music-note` icons, immediate seek sync, and opaque top-pinned Frame-1 Home skeleton with `FINAL_LOGCAT_ERRORS=0`.
- **Performance:** Desktop `UI_INTERACTIONS_20261206_post_oi020.md` + Android `PERFETTO_ANALYSIS_20261206.md` (`home_first_frame=22.758ms`, `first_tap=6.392ms`).

Do not read "Implemented" as "Verified": see `Feature_Status.md`, `01_Project_Overview/kb/OPEN_ITEMS.md`, and `04_Test_Results/Device_Test_Results.md`.
