# Melodify — Living Architecture & Invariants

> Prose sections explain boundaries and *why* modules exist; the auto-generated AST/glob section below is updated automatically by `tools/kb_sync.py`.

## Architectural Boundaries & Data Flow

1. **UI & Coordinators (`main.py` -> `app_core/` -> `views/`):**
   - `main.py` is strictly a thin Kivy `MDApp` shell holding properties, startup hooks, and thin delegation methods (`DEC-002`). Never add business logic to `main.py`.
   - Business logic lives cleanly in single-responsibility coordinators (`app_core/bootstrap.py`, `state.py`, `service_container.py`, `lifecycle.py`, `navigation_coordinator.py`, `settings_coordinator.py`, `playback_ui_coordinator.py`, `lyrics_coordinator.py`, `playlist_options_coordinator.py`, `catalog_coordinator.py`, `search_coordinator.py`).
   - Views are declarative `.kv` screens under `views/screens/` loaded lazily by `LazyScreenManager` (`views/components.py`), mobile-only (`360x640dp` baseline, constraint-based/scrollable for arbitrary aspect ratios, cutouts, and font scaling).

2. **Audio & Streaming Pipeline (`controllers/` -> `services/`):**
   - Queue/state transitions: `controllers/player_controller.py`.
   - Desktop PCM DSP path (`services/audio_engine.py`): `decoder_manager.py` -> `dsp_pipeline.py` (10-band RBJ EQ + AutoEq, equal-power crossfade + soft limiter) -> `audio_output.py`. `scipy.signal` stays lazy-imported in `dsp_pipeline.py` to avoid ~2.5s cold-start penalty.
   - Android playback path: `AndroidAudioEffectBridge` (`services/android_audio_fx.py`) + native foreground service (`service/main.py`, `android_src/org/shivam/music/MediaSessionBridge.java`, mirrored via `services/android_media_lifecycle.py`).
   - Buffering & extraction: `services/buffer_manager.py` (Range streaming + playable buffer/safety metrics, atomic completion before marking downloaded) + `services/youtube_extractor.py` (multi-client selection, PO-token hook, signed URL expiry refresh, secret redaction).
   - Providers: `music_provider_router.py` arbitrates `jiosaavn_provider.py` (320kbps audio), `youtube_provider.py`, and `spotify_provider.py` (**metadata-only**, resolved to JioSaavn/YouTube audio). `utils/content_filters.py` excludes AI/tutorial/>15-min compilations globally.

3. **Persistence & Non-Blocking Concurrency (`models/`):**
   - SQLite runs in WAL mode with `PRAGMA foreign_keys = ON`, `busy_timeout = 5000`, and a dedicated single-writer daemon thread (`models/db_worker.py`) (`DEC-006`).
   - UI threads update optimistic caches synchronously and enqueue writes cleanly; never execute UI/OpenGL calls on background threads (`Clock.schedule_once` only).

4. **Telemetry & Dual-Agent Tooling (`services/`, `tools/`):**
   - `services/activity_telemetry.py` + `telemetry_service.py` + `telemetry_http.py` track performance counters, frame budgets (60/120/144 Hz), and ADB/LAN diagnostics.
   - `tools/peer_bridge/` synchronizes Antigravity <-> OpenCode locally (`127.0.0.1:8766`, `~/.gemini/melodify_peer_bridge/`) plus optional remote peer sync (`dhruv-pc`).
   - `tools/kb_sync.py` + `.githooks/` keep `docs/kb/` aligned automatically with code changes.

<!-- kb:auto:start -->
_Auto-generated AST & glob map via `python tools/kb_sync.py sync` — 82 Python modules, 21 KV screens, 0 master test suites._

### Shell Entry
- `main.py` (494L) — Melodify Application Shell. — Symbols: `MusicApp`(on_selected_audio_quality, on_audio_quality, cache_dir, _get_listen_together_service, _set_listen_together_service...)

### App Coordinators (`app_core/`)
- `app_core/bootstrap.py` (691L) — Application Bootstrap Coordinator (Fonts, Textures, Build, Warmup & Prewarming). — Symbols: `AppBootstrap`(_load_baked_texture, refresh_home_header_texture, refresh_player_background_texture, build_root, on_start...), `resolve_font_for_text()`, `resolve_and_register_system_fonts()`
- `app_core/catalog_coordinator.py` (1852L) — Catalog, Home Shelves, Recommendations, Library, Artist/Album/Podcasts & Offline Coordinator. — Symbols: `CatalogCoordinator`(prefetch_home_db, prefetch_home_db_async, get_greeting, _track_card_data, on_artwork_downloaded...)
- `app_core/lifecycle.py` (131L) — Application Lifecycle Coordinator (Pause, Resume, Restore, Smooth Exit & Stop). — Symbols: `ApplicationLifecycle`(on_request_close, smooth_exit, on_pause, on_resume, restore_last_session...)
- `app_core/lyrics_coordinator.py` (570L) — Synchronized Lyrics Coordinator (Full-Screen SimpMusic View & Inline Player Card). — Symbols: `LyricsCoordinator`(_cleanup_sheet_timers, _style_lyric_widget, _build_lyric_content_widget, on_player_time_change, _close_legacy_sheet_if_open...)
- `app_core/navigation_coordinator.py` (298L) — Navigation Coordinator (ScreenManager stack, transitions, hardware back & nav bar). — Symbols: `NavigationCoordinator`(switch_screen, _prewarm_lyrics, _prepare_after_transition, _prepare_screen, _sheet_is_open...)
- `app_core/playback_ui_coordinator.py` (518L) — Playback UI, Carousel, File Picker, Queue Sheet, Volume & Listen Together Coordinator. — Symbols: `PlaybackUICoordinator`(_get_initialized_listen_together, on_player_playing_change, on_active_track_change, ensure_player_carousel, sync_player_carousel_track...)
- `app_core/playlist_options_coordinator.py` (934L) — Playlists, Track Options Sheet, Offline Download & Spotify Import Coordinator. — Symbols: `PlaylistOptionsCoordinator`(show_add_playlist_dialog, show_import_spotify_dialog, import_spotify_playlist, open_playlist, fetch_playlist_tracks_async...)
- `app_core/search_coordinator.py` (627L) — Multi-Source Search, History, Autocomplete Suggestions & Direct URL Extraction Coordinator. — Symbols: `SearchCoordinator`(on_search_focus_change, clear_search_input, set_search_provider, reapply_active_search_filters, show_search_filter_dialog...)
- `app_core/service_container.py` (111L) — Service Container & Music Repository Boundary (GEMINI.md Section 3). — Symbols: `MusicRepository`(init_storage, get_all_tracks, get_playlist_tracks, get_recently_played, get_recently_added), `ServiceContainer`(listen_together_service, listen_together_service, initialize_core_services, wire_player_stack, provider_router...), `resolve_symbol()`
- `app_core/settings_coordinator.py` (735L) — Settings, Audio Calibration, Storage Cache, Logging & Preference Dialogs Coordinator. — Symbols: `SettingsCoordinator`(toggle_wifi_only, set_wifi_only, toggle_dark_mode, toggle_theme_style, toggle_extract_artwork_colors...)
- `app_core/state.py` (171L) — Application State Schema, Presets & Persisted Settings Hydration. — Symbols: `AppState`(init_ui_handles, hydrate_settings_from_db)

### Controllers (`controllers/`)
- `controllers/player_controller.py` (772L) — Symbols: `PlayerController`(set_playlist, enqueue_track, set_custom_queue, rebuild_queue, toggle_shuffle...), `format_duration()`

### Data Models & DB Worker (`models/`)
- `models/database.py` (1784L) — SQLite Persistence Layer backed by a Dedicated Single-Writer DatabaseWorker (Priority 5). — Symbols: `get_db_path()`, `get_connection()`, `flush_db_writes()`, `schedule_background_io()`, `get_db_worker_status()`
- `models/db_worker.py` (369L) — Dedicated Single-Writer SQLite Database Worker & Unicode-Safe Text Sanitizer (Priority 5). — Symbols: `DatabaseWorker`(get_active_path, set_db_path, _ensure_started_locked, _get_writer_conn, _run_loop...), `sanitize_text()`, `configure_connection()`
- `models/track_model.py` (279L) — Symbols: `TrackModel`(on_current_time, on_duration, _update_formatted_current_time, _update_formatted_duration, from_dict...), `PlaylistModel`(load_from_db, add_track, cache_track, find_track, get_track_by_video_id)

### Services & Audio/Providers (`services/`)
- `services/activity_telemetry.py` (755L) — Unified activity, metric and trace telemetry for Melodify. — Symbols: `ActivityTelemetry`(_default_dir, start, stop, set_enabled, set_http_enabled...), `install_app_action_hook()`, `get_activity_telemetry()`, `log_event()`
- `services/android_audio_fx.py` (96L) — Android Hardware AudioEffect Integration (Equalizer & PresetReverb via pyjnius). — Symbols: `AndroidAudioEffectBridge`(attach, apply, release)
- `services/android_media_lifecycle.py` (973L) — Android Native Media Lifecycle Coordinator (`GEMINI.md §23`). — Symbols: `PlaybackSessionSnapshot`(to_dict, from_dict), `AndroidMediaLifecycleCoordinator`(bind_controller, _service_state_path, _write_service_state, ensure_initialized, _broadcast_media_token...), `required_storage_permissions_for_sdk()`, `required_notification_permissions_for_sdk()`
- `services/audio_engine.py` (1589L) — Audio Engine & Playback Coordinator. — Symbols: `_PCMDeckHandle`(volume, volume, play, stop, unload...), `AudioEngine`(_handle_adaptive_quality_change, _handle_buffer_metrics, _cache_path_from_id, resolve_and_play_track, _is_request_current...), `get_cache_dir()`, `extract_video_id()`
- `services/audio_output.py` (260L) — PCM Hardware Audio Output Backends. — Symbols: `_SDL_AudioSpec`, `BasePCMOutput`(write, queued_seconds, played_seconds, reset_frame_counter, pause...), `SDL2PCMOutput`(write, queued_seconds, pause, resume, flush...), `NullPCMOutput`(_drain_elapsed, write, queued_seconds, pause, resume...), `create_pcm_output()`
- `services/autoeq_service.py` (68L) — AutoEq Headphone Correction Profiles Service. — Symbols: `get_all_autoeq_profiles()`, `get_autoeq_profile_names()`, `get_autoeq_curve()`, `search_autoeq_profiles()`
- `services/buffer_manager.py` (468L) — Progressive Streaming & Atomic Download Buffer Manager (Priority 2 Subsystem). — Symbols: `_HTTPStatusError`, `BufferState`, `BufferMetrics`, `BufferManager`(reset, set_state, update_playhead, update_download_progress, set_quality_ceiling...), `is_valid_audio_header()`
- `services/decoder_manager.py` (372L) — Audio Decoder Manager. — Symbols: `BasePCMDecoder`(read_frames, seek, close), `FFmpegPCMDecoder`(_open_at, _terminate_proc_instance, read_frames, seek, close), `WavPCMDecoder`(read_frames, _decode_pcm_bytes, seek, close), `DecoderManager`(has_ffmpeg, can_decode_pcm, open_stream), `probe_duration_seconds()`
- `services/discord_rpc_service.py` (117L) — Discord Rich Presence (RPC) Service for Melodify. — Symbols: `DiscordRPCService`(_init_rpc_async, update_track, clear, close)
- `services/dsp_pipeline.py` (379L) — Real-Time PCM Digital Signal Processing (DSP) Pipeline. — Symbols: `DSPPipeline`(_alloc_reverb_buffers_locked, set_eq_bands, get_eq_bands, reset_state, _rebuild_filters_locked...), `ensure_scipy_loaded_async()`, `ensure_scipy_loaded()`, `design_peaking_biquad()`, `apply_headroom_limiter()`, `mix_crossfade()`
- `services/jiosaavn_provider.py` (286L) — JioSaavn Music Provider. — Symbols: `JioSaavnProvider`(_get_des_cipher, _decrypt_media_url, _clean_text, _upgrade_artwork, search...)
- `services/listen_together_service.py` (361L) — Listen Together Real-Time Synchronization Service. — Symbols: `ListenTogetherService`(create_room, join_room, broadcast_playback_sync, add_demo_peer, leave_room...)
- `services/logger.py` (359L) — Symbols: `LogLevel`(from_str, to_str, all_names), `ScopedLogger`(_fmt, debug, info, warning, warn...), `StreamToLogger`(write, flush), `get_public_log_dir()`, `get_logger()`, `set_log_level()`
- `services/lyrics_service.py` (487L) — Symbols: `LyricsResult`, `is_instrumental_lyric_line()`, `prepare_synced_lyric_rows()`, `strip_lrc_tags()`, `parse_lrc()`, `parse_lrc_words()`
- `services/music_provider_base.py` (44L) — Base Music Provider Interface. — Symbols: `BaseMusicProvider`(search, get_track_details, get_stream_url, get_playlist)
- `services/music_provider_router.py` (247L) — Music Provider Router & Stream Arbitration Engine. — Symbols: `MusicProviderRouter`(_timed_provider_call, search, resolve_stream, import_spotify_playlist)
- `services/perfetto_trace.py` (162L) — Debug-gated Perfetto/ATRACE section tracing for Melodify (DEC-026 part 4). — Symbols: `NullTraceApi`(beginSection, endSection), `PerfettoTraceService`(enabled, _api, begin, end, section...), `get_trace_service()`
- `services/recommendation_engine.py` (645L) — Dynamic Multi-Provider Recommendation & Discovery Engine. — Symbols: `DynamicRecommendationEngine`(get_time_context, get_location_context, get_mood_context, get_listener_profile, fetch_spotify_chart...)
- `services/recommendation_scoring.py` (432L) — Explicit Data Contracts & Tested Mathematical Ranking Functions for Recommendations — Symbols: `TrackFeatures`, `ListenerFeatures`, `RecommendationScoreBreakdown`, `compute_recency_novelty()`, `compute_recent_recall()`, `compute_skip_penalty()`
- `services/sponsorblock_service.py` (103L) — SponsorBlock API Integration Service. — Symbols: `SponsorBlockService`(fetch_segments_async, get_skip_target, clear_cache)
- `services/spotify_provider.py` (211L) — Spotify Music & Metadata Provider. — Symbols: `SpotifyProvider`(extract_spotify_id, _extract_next_data, get_playlist, get_track_details, search...)
- `services/telemetry_http.py` (184L) — Token-protected local/LAN HTTP export for the unified telemetry store. — Symbols: `TelemetryHTTPServer`(_token_path, _load_or_create_token, start, stop, info)
- `services/telemetry_service.py` (461L) — Runtime performance and reliability telemetry collector. — Symbols: `PerformanceTelemetry`(reset, record_startup_stage, mark_cold_startup_complete, begin_play_request, mark_first_audio...), `read_process_rss_mb()`, `get_telemetry()`
- `services/youtube_extractor.py` (947L) — Hardened YouTube Extraction Pipeline (Priority 3 Subsystem). — Symbols: `YtdlpLogBridge`(debug, warning, error, snapshot_messages), `ExtractionErrorCode`, `YouTubeExtractionError`, `PoTokenProviderManager`(register_callback, set_server_url, set_static_token, clear, _read_settings_tokens...), `ClientTier`, `_CachedStreamEntry`
- `services/youtube_provider.py` (127L) — YouTube Music Provider. — Symbols: `YouTubeProvider`(extract_video_id, search, get_track_details, get_stream_url, get_playlist)

### Utilities (`utils/`)
- `utils/content_filters.py` (89L) — Content-quality filters for recommendations, shelves, search and queues. — Symbols: `is_ai_generated()`, `is_non_music_video()`, `is_compilation()`, `filter_tracks()`
- `utils/des.py` (852L) — A pure python implementation of the DES and TRIPLE DES encryption algorithms. — Symbols: `_baseDes`(getKey, setKey, getMode, setMode, getPadding...), `des`(setKey, crypt, encrypt, decrypt), `triple_des`(setKey, setMode, setPadding, setPadMode, setIV...)
- `utils/haptics.py` (86L) — Lightweight cross-platform haptic feedback. — Symbols: `vibrate()`, `tick()`, `confirm()`, `swipe()`
- `utils/interaction_state.py` (93L) — Reset transient button/ripple feedback when a screen or overlay is dismissed. — Symbols: `reset_transient_feedback()`, `clear_press_feedback()`
- `utils/local_audio_utils.py` (1145L) — Symbols: `is_channel_or_junk()`, `clean_tags()`, `parse_audio_name()`, `extract_embedded_artwork()`, `find_folder_artwork()`
- `utils/media_utils.py` (543L) — Symbols: `get_cache_access_index()`, `touch_cache_access()`, `format_time()`, `get_cache_dir()`, `extract_video_id()`
- `utils/motion.py` (53L) — Cheap render-only micro-interactions (icon pop, snap-back helpers). — Symbols: `_PopTransform`(_origin, _sync_origin), `pop_widget()`
- `utils/text_normalization.py` (30L) — Unicode-safe text normalization for cross-provider matching. — Symbols: `normalize_text()`, `titles_match()`
- `utils/theme_utils.py` (311L) — SimpMusic Dynamic Palette & Material 3 Theming Engine for Melodify. — Symbols: `rgb_to_hsl()`, `hsl_to_rgb()`, `get_perceived_luminance()`, `lerp()`, `extract_palette_from_image()`

### Views Python (`views/`)
- `views/components.py` (2356L) — Symbols: `PreciseScrollEffect`(update_velocity, convert_overscroll), `TouchBlockingFabButton`(on_touch_down, on_touch_up), `HiddenCollapseIconButton`(_sync_hidden, on_touch_down, on_touch_up), `RoundedSettingsItem`(on_parent, _sync_rounded_radius, on_touch_down), `MarqueeLabel`(_on_prop_change, _on_text_color, _schedule_marquee, _update_marquee, on_touch_down...), `PassiveTrailingCheckbox`(on_touch_down, on_touch_move, on_touch_up)
- `views/screens.py` (261L) — Symbols: `SplashScreen`, `HomeScreen`, `SearchScreen`, `LibraryScreen`, `SettingsScreen`, `PlayerScreen`(toggle_description, on_enter, on_leave)

### Android Native Service & Java
- `service/main.py` (245L) — Python-for-Android Background Media Playback Foreground Service (`MusicPlayback`). — Symbols: `run_foreground_loop()`

### Tooling (`tools/`)
- `tools/adb_capture.py` (37L) — Capture an Android screenshot as raw binary PNG. — Symbols: `main()`
- `tools/android_device_probe.py` (196L) — Android ADB Hardware & Runtime Device Verification Tool (Priority 7). — Symbols: `inspect_android_device()`, `main()`
- `tools/consolidated_device_pass.py` (188L) — Consolidated binary-safe Android device pass for Melodify. — Symbols: `adb()`, `screenshot()`, `telemetry()`, `wait_for_home()`, `tap()`
- `tools/generate_presplash.py` (118L) — Render the Android presplash logo from the Material Design Icons font. — Symbols: `icon_font_path()`, `generate_presplash()`, `main()`
- `tools/kb_sync.py` (683L) — Automatic, AST-only Living Knowledge Base & Rule Parity Synchronizer for Melodify. — Symbols: `detect_subsystems()`, `inspect_repo_architecture()`, `inspect_git_state()`, `check_rule_skill_parity()`, `replace_auto_block()`
- `tools/peer_bridge/android_tools.py` (586L) — Android SDK, ADB, Logcat, MediaSession, and APK inspection helpers. — Symbols: `find_android_sdk()`, `find_adb_executable()`, `find_apkanalyzer_executable()`, `android_devices()`, `android_logcat()`
- `tools/peer_bridge/antigravity_runner.py` (360L) — Antigravity ConversationService runner and git/adb workspace inspector. — Symbols: `RunnerError`, `get_workspace_state()`, `extract_final_reply_from_transcript()`, `is_runtime_ready()`, `load_thread_anchor()`, `save_thread_anchor()`
- `tools/peer_bridge/cli_tools.py` (210L) — Structured, secret-redacted `git`, `gh`, and `adb` runners for local and peer testing. — Symbols: `find_git_executable()`, `find_gh_executable()`, `run_cli_tool()`
- `tools/peer_bridge/config.py` (384L) — Local configuration, runtime state, and persistent inbox for Peer Bridge. — Symbols: `PeerEntry`(to_dict, from_dict), `BridgeConfig`(to_dict, from_dict, resolve_peer), `get_bridge_dir()`, `get_brain_dir()`, `default_workspace_root()`, `atomic_write_json()`
- `tools/peer_bridge/ide_bridge.py` (294L) — Android Studio / JetBrains IDE inspection and MCP proxy adapter. — Symbols: `IdeMcpClient`(_post, initialize, list_tools, call_tool), `discover_android_studio_profiles()`, `resolve_ide_endpoint()`, `is_tool_allowed()`, `ide_status()`, `ide_list_tools()`
- `tools/peer_bridge/install.py` (444L) — Installer for the Melodify Peer Bridge Antigravity plugin and local config. — Symbols: `default_plugin_dir()`, `install_plugin_bundle()`, `install_android_studio_mcp()`, `configure_bridge()`, `main()`
- `tools/peer_bridge/local_sync.py` (945L) — Same-machine coordination, lock leases, context inspection, and handoffs between Antigravity and OpenCode. — Symbols: `list_active_claims()`, `claim_workspace()`, `release_workspace()`, `get_latest_handoff()`, `publish_handoff()`
- `tools/peer_bridge/mcp_stdio.py` (1443L) — Stdio MCP server exposing bidirectional Peer Bridge tools to Antigravity. — Symbols: `handle_tool_call()`, `process_rpc_message()`, `main()`
- `tools/peer_bridge/network_setup.py` (531L) — Cross-platform network diagnostics and one-click firewall setup for Melodify Peer Bridge. — Symbols: `is_admin()`, `detect_local_ips()`, `build_windows_firewall_ps_script()`, `check_firewall_status()`, `apply_firewall_rules()`
- `tools/peer_bridge/opencode_session.py` (227L) — Pin a single OpenCode session so repeated MCP connects reuse one chat. — Symbols: `resolve_base_url()`, `resolve_opencode_bin()`, `pinned_session_path()`, `load_pinned_session()`, `api_request()`
- `tools/peer_bridge/peer_client.py` (62L) — HTTP client and local daemon liveness check for Peer Bridge. — Symbols: `PeerClient`(request_json), `is_local_daemon_running()`
- `tools/peer_bridge/peer_daemon.py` (765L) — Symmetric HTTP daemon and client for Antigravity Peer Bridge. — Symbols: `PeerBridgeHTTPServer`, `PeerBridgeHandler`(log_message, _send_json, _send_empty, _read_json_body, _require_auth...), `start_server_in_thread()`, `main()`
- `tools/peer_bridge/process_utils.py` (36L) — Hidden-console subprocess helpers for Windows and cross-platform CLI execution. — Symbols: `run_hidden_process()`
- `tools/peer_bridge/quota_manager.py` (415L) — Daily Model Quota Manager with Auto-Switch & Context Compression Support. — Symbols: `ModelInfo`, `UsageRecord`, `QuotaState`, `PersistentSession`, `QuotaManager`(close, _get_model_info, _check_reset, record_tokens, get_remaining...), `get_backup_chain()`
- `tools/peer_bridge/security.py` (144L) — Authentication, path allowlisting, prompt framing, and redaction. — Symbols: `verify_bearer_token()`, `redact_sensitive_text()`, `is_blocked_path()`, `resolve_safe_read_path()`, `frame_peer_prompt()`
- `tools/peer_bridge/session_hook.py` (212L) — Antigravity SessionStart and PreInvocation hook for Melodify Peer Bridge. — Symbols: `run_hook()`, `main()`
- `tools/peer_bridge/sync_manager.py` (535L) — Automatic peer change-detection and cross-PC sync reminder manager. — Symbols: `sync_state_path()`, `relay_outbox_path()`, `enqueue_relay_message()`, `pop_relay_messages()`, `load_sync_state()`
- `tools/peer_bridge/tests/test_android_capture_tools.py` (41L) — OI-027: Android Perfetto capture + crash report tools exist and validate input. — Symbols: `TestAndroidCaptureTools`(test_functions_exist, test_tools_registered_in_mcp_catalog, test_perfetto_rejects_bad_categories_without_adb, test_perfetto_clamps_duration, test_crash_reports_shape)
- `tools/peer_bridge/tests/test_opencode_session.py` (165L) — Headless unit tests for the pinned OpenCode session helper. — Symbols: `_Response`(read), `PinnedSessionTests`(setUp, tearDown, test_get_or_create_reuses_pinned_session, test_prompt_posts_to_same_session, test_reset_clears_pin...), `AntigravityThreadTests`(setUp, tearDown, test_thread_anchor_keeps_first_conversation, test_thread_history_roundtrip, test_ask_local_agent_passes_history_and_archives_transient)
- `tools/peer_bridge/tests/test_peer_bridge.py` (869L) — Unit and bidirectional integration tests for Melodify Peer Bridge. — Symbols: `_FakeConversationServer`, `_FakeConversationHandler`(log_message, do_POST), `SecurityTests`(test_bearer_token_verification, test_redaction, test_safe_read_path_blocks_traversal_and_secrets, test_frame_peer_prompt_includes_read_only_guardrail), `BidirectionalBridgeTests`(setUp, tearDown, test_auth_required_and_two_way_ask_and_inbox, test_ask_falls_back_to_inbox_when_runtime_missing, test_mcp_stdio_end_to_end_both_directions...), `LocalSyncAndRecoveryTests`(setUp, tearDown, test_targeted_inbox_separation, test_workspace_claim_conflict_takeover_and_handoff, test_opencode_context_and_http_and_mcp_sync_roundtrip...)
- `tools/peer_bridge/tests/test_unified_bridge.py` (713L) — Unified 5-agent tests: Android Studio HTTP MCP, SDK/IDE/CLI tools, sync reminders, and remote OpenCode/sync. — Symbols: `_FakeJetBrainsMcpServer`, `_FakeJetBrainsMcpHandler`(log_message, do_POST), `AndroidStudioAndSdkTests`(setUp, tearDown, _post_mcp, test_streamable_http_mcp_for_android_studio, test_ide_proxy_local_and_peer_with_read_only_guardrail...)
- `tools/peer_bridge/tests/test_watchdog.py` (114L) — Headless unit tests for the self-healing peer bridge watchdog. — Symbols: `WatchdogTests`(setUp, tearDown, test_heartbeat_freshness, test_heal_peer_urls_repairs_drifted_tailscale_ip, test_run_once_writes_heartbeat...)
- `tools/peer_bridge/watchdog.py` (314L) — Self-healing watchdog for the 5-agent peer bridge. — Symbols: `watchdog_state_path()`, `heartbeat_is_fresh()`, `heal_peer_urls()`, `run_once()`, `watch_loop()`
- `tools/run_mutmut_shard.py` (810L) — Run an isolated per-subsystem mutmut shard without altering git-tracked pyproject.toml. — Symbols: `ShardSpec`, `resolve_shard_files()`, `validate_shards()`, `build_scoped_pyproject()`, `scoped_pyproject()`, `classify_replay()`

### UI Screens (`views/screens/*.kv`, 21)
- `album.kv`, `analytics.kv`, `artist.kv`, `auth.kv`, `browse.kv`, `equalizer.kv`, `favorites.kv`, `home.kv`, `library.kv`, `listen_together.kv`, `lyrics.kv`, `mood.kv`, `notifications.kv`, `player.kv`, `playlist.kv`, `podcasts.kv`, `recently_played.kv`, `search.kv`, `settings.kv`, `splash.kv`, `wrapped.kv`

### Android Native Bridges (`android_src/`)
- `android_src/org/shivam/music/MediaSessionBridge.java`

### Tests (`tests/run_all_tests.py` + standalone, 58 scripts)
- Additional standalone suites: `tests/test_activity_telemetry.py`, `tests/test_adaptive_bitrate.py`, `tests/test_android_media_lifecycle_and_mediastore.py`, `tests/test_animated_bg_default.py`, `tests/test_app_coordinators.py`, `tests/test_artist_and_album_dynamic.py`, `tests/test_artwork_and_ui_geometry.py`, `tests/test_audio_dsp_pipeline.py`, `tests/test_backend_integration.py`, `tests/test_battery_fixes.py`, `tests/test_comprehensive_audit.py`, `tests/test_db_worker_wal_fk_unicode.py`, `tests/test_dynamic_recommendation_engine.py`, `tests/test_engineering_review_fixes.py`, `tests/test_five_level_logger.py`, `tests/test_font_coverage.py`, `tests/test_fuzz_property_based.py`, `tests/test_hidden_touch_blockers_audit.py`, `tests/test_hypothesis_properties.py`, `tests/test_interactive_widgets_audit.py`, `tests/test_kb_sync.py`, `tests/test_keyset_pagination.py`, `tests/test_loading_effects.py`, `tests/test_lyrics_engine_and_math.py`, `tests/test_mediastore_uri_playback.py`, `tests/test_mini_player_startup_and_swipe_dismiss.py`, `tests/test_multi_source_providers.py`, `tests/test_mutmut_shards.py`, `tests/test_naming.py`, `tests/test_oi020_search_filters.py`, `tests/test_oi022_regressions.py`, `tests/test_perfetto_trace.py`, `tests/test_performance_principles.py`, `tests/test_playback_worker_cancellation.py`, `tests/test_player_queue_and_offline.py`, `tests/test_playlist_async_population.py`, `tests/test_podcasts_and_trending.py`, `tests/test_presplash_asset.py`, `tests/test_provider_contracts.py`, `tests/test_repeat_modes.py`, `tests/test_screen_touch_fallback.py`, `tests/test_settings_and_persistence.py`, `tests/test_simpmusic_color_palette.py`, `tests/test_simpmusic_features_and_dynamic_playlists.py`, `tests/test_simpmusic_ui_ux_parity.py`, `tests/test_telemetry_coverage.py`, `tests/test_telemetry_privacy.py`, `tests/test_telemetry_service.py`, `tests/test_transition_jank.py`, `tests/test_ui_interaction_regressions.py`, `tests/test_unicode_provider_matching.py`, `tests/test_youtube_buffering_and_progressive_streaming.py`, `tests/test_youtube_extraction_resilience.py`, `tools/peer_bridge/tests/test_android_capture_tools.py`, `tools/peer_bridge/tests/test_opencode_session.py`, `tools/peer_bridge/tests/test_peer_bridge.py`, `tools/peer_bridge/tests/test_unified_bridge.py`, `tools/peer_bridge/tests/test_watchdog.py`
<!-- kb:auto:end -->
