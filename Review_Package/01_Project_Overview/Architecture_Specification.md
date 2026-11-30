# KivyMusicApp — Architecture Specification (review update, 2026-11-30)

This is an **update** to the project's existing engineering contract (`GEMINI.md` at repository root), not a greenfield design. It separates what is designed, what exists in source, and what has actually been tested. Status vocabulary is defined in `Feature_Status.md`.

## 1. Scope and intent

KivyMusicApp is a Kivy/KivyMD 2.0 mobile-first music player (360×640 dp reference viewport) that streams real audio from YouTube/JioSaavn, imports local files, and exposes synchronized lyrics, playlists, dynamic recommendations, EQ/DSP, and Android media controls. SimpMusic (`D:\SimpMusic`) is the UI/UX reference. No mock content is allowed on production screens (`GEMINI.md` §12).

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
| Bundled OFL Noto Sans Devanagari for mixed-script labels | Covers Latin + Devanagari in one face; avoids tofu without Pango font fallback on Android sdl2 text provider | CJK/Cyrillic coverage not guaranteed by this face; not measured |
| Canvas-scale icon pop (`utils/motion.py`) | No layout invalidation or texture regeneration on tap | Frame pacing of pop not measured on device |
| KivyMD `FadeTransition(0.18)` for tabs, directional slides for drill-down | Meets 150–200 ms crossfade target; preserves back-stack semantics | Device visual smoothness not measured |
| Explicit `always_release=True` + state-layer reset on touch end | Fixes stuck highlights when a touch ends off-widget or a sheet grabs it | Desktop hover semantics intentionally sacrificed for touch correctness |

## 6. Verification posture

- Unit: pure math/parser/queue state tests.
- Integration/headless: 25-suite battery, zero exceptions across all screens, geometry/touch routing, real SQLite, real network provider probes; audio device/DSP tiers are desktop-verified only.
- Device: one physical phone (SM-A176B) probed with v0.1.4; v0.1.9 APK downloaded but not yet installed because the phone was disconnected at package creation.
- Performance: headless screen benchmark + desktop runtime telemetry; no Perfetto trace captured yet.

Do not read "Implemented" as "Verified": see `Feature_Status.md` and `04_Test_Results/Device_Test_Results.md`.
