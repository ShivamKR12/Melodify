# Feature Specification: Baseline Specification

**Feature Branch**: `[001-baseline-specification]`

**Created**: 2026-12-12

**Status**: Draft

**Input**: User description: "Establish baseline specification for the existing Kivy/KivyMD 2.0 Melodify mobile music application, encompassing the current mobile-first UI, coordinator-based business logic architecture (app_core/), dedicated SQLite WAL persistence (models/), multi-provider audio streaming engine (services/), and native Android media integration as defined in docs/kb/ARCHITECTURE.md."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Mobile Music Streaming (Priority: P1)

Users can stream music from YouTube, JioSaavn, and Spotify (metadata only) on a mobile-first interface with a 360x640dp reference viewport.

**Why this priority**: Core value proposition - mobile music streaming is the primary use case.

**Independent Test**: Can be fully tested by launching the app on Android/desktop preview, searching for a track, and playing it end-to-end.

**Acceptance Scenarios**:

1. **Given** the app is launched, **When** the user searches for a track, **Then** results from JioSaavn/YouTube/Spotify appear within 3 seconds.
2. **Given** a track is selected, **When** playback starts, **Then** audio begins within 2 seconds with progressive buffering.
3. **Given** playback is active, **When** the user navigates away, **Then** audio continues in background via Android foreground service.

### User Story 2 - Local Library Management (Priority: P1)

Users can browse, organize, and play local audio files with full metadata support.

**Why this priority**: Essential for offline playback and personal library integration.

**Independent Test**: Can be fully tested by adding local files, verifying metadata extraction, and playing offline.

**Acceptance Scenarios**:

1. **Given** local audio files exist on device, **When** the user opens the Library screen, **Then** tracks appear with correct metadata (title, artist, album, artwork).
2. **Given** a local track is selected, **When** playback starts, **Then** audio plays without network dependency.
3. **Given** the user creates a playlist, **When** tracks are added, **Then** playlist persists across app restarts.

### User Story 3 - Synchronized Lyrics Display (Priority: P2)

Users can view synchronized (LRC) lyrics in a full-screen SimpMusic-style view with word-level highlighting.

**Why this priority**: Key differentiator matching SimpMusic M3 Expressive UI parity goal.

**Independent Test**: Can be fully tested by playing a track with LRC lyrics and verifying synchronization.

**Acceptance Scenarios**:

1. **Given** a track with LRC lyrics is playing, **When** the user opens the lyrics screen, **Then** lyrics display with current line highlighted.
2. **Given** lyrics are displayed, **When** playback position changes, **Then** highlighting updates in real-time (<100ms latency).
3. **Given** no lyrics are available, **When** the user opens the lyrics screen, **Then** an appropriate empty state is shown.

### User Story 4 - Audio DSP & Equalization (Priority: P2)

Users can apply 10-band parametric EQ, AutoEq headphone profiles, crossfade, and soft limiting on desktop.

**Why this priority**: Audio quality features differentiate from basic players.

**Independent Test**: Can be fully tested by enabling EQ, selecting a preset, and verifying frequency response changes.

**Acceptance Scenarios**:

1. **Given** the equalizer screen is open, **When** the user adjusts a band, **Then** audio output reflects the change immediately.
2. **Given** an AutoEq profile is selected, **When** playback starts, **Then** the correction curve is applied to the output.
3. **Given** crossfade is enabled, **When** track transitions occur, **Then** equal-power crossfade is audible without gaps.

### User Story 5 - Android Native Integration (Priority: P1)

The app integrates with Android MediaSession, MediaStyle notifications, Now Bar, and media button callbacks.

**Why this priority**: Required for system-level media controls and background playback reliability.

**Independent Test**: Can be fully tested on Android device verifying notification controls, lock screen controls, and headset buttons.

**Acceptance Scenarios**:

1. **Given** playback is active, **When** the user views the notification shade, **Then** MediaStyle notification shows with play/pause, next/previous, and artwork.
2. **Given** the device is locked, **When** playback is active, **Then** media controls appear on lock screen/Now Bar.
3. **Given** a Bluetooth headset is connected, **When** the user presses play/pause, **Then** the app responds correctly.

### Edge Cases

- What happens when network connectivity is lost during streaming? → Progressive cache allows continued playback; graceful degradation to cached content.
- How does system handle corrupted local audio files? → Graceful skip with user notification; file marked for re-scan.
- What happens when SQLite WAL database is locked? → Busy timeout (5000ms) with retry; UI remains responsive via optimistic caches.
- How does the app handle Android foreground service termination? → State persisted via `PlaybackSessionSnapshot`; auto-restore on next launch.
- What happens when yt-dlp extraction fails? → Multi-client fallback (Android, Web, TV clients); PO-token refresh; user-facing error after all retries.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST provide a mobile-first UI with 360x640dp reference viewport, constraint-based layouts for varying aspect ratios.
- **FR-002**: System MUST support multi-source music streaming from JioSaavn (320kbps), YouTube (adaptive), and Spotify (metadata only).
- **FR-003**: System MUST implement coordinator-based architecture with single-responsibility coordinators in `app_core/`.
- **FR-004**: System MUST use SQLite WAL mode with `PRAGMA foreign_keys=ON`, `synchronous=NORMAL`, `busy_timeout=5000`.
- **FR-005**: System MUST implement single-writer `DatabaseWorker` daemon thread for all database writes.
- **FR-006**: System MUST implement progressive streaming with Range requests, playable buffer metrics, and atomic download completion.
- **FR-007**: System MUST implement hardened YouTube extraction with multi-client selection, PO-token hook, and signed URL expiry refresh.
- **FR-008**: System MUST implement 10-band RBJ parametric EQ with AutoEq profile support on desktop via lazy-loaded SciPy.
- **FR-009**: System MUST implement equal-power crossfade and soft limiter in the DSP pipeline.
- **FR-010**: System MUST implement Android `AudioEffect` bridge (Equalizer, PresetReverb) for on-device DSP.
- **FR-011**: System MUST implement synchronized LRC lyrics parsing with word-level timing and full-screen display.
- **FR-012**: System MUST implement Android MediaSession/MediaStyle notification with Media3/Now Bar metadata.
- **FR-013**: System MUST implement foreground service (`MusicPlayback`) for background audio playback.
- **FR-014**: System MUST implement content filters excluding AI-generated, tutorial, and >15-min compilation tracks globally.
- **FR-015**: System MUST implement dynamic theming with artwork palette extraction (debounced per GEMINI.md §10).
- **FR-016**: System MUST register `NotoSansDevanagari.ttf` as `AppUnicodeFont` for mixed-script lyrics/titles.
- **FR-017**: System MUST implement structured telemetry with redaction, bounded cardinality, and token-protected LAN/ADB HTTP export.
- **FR-018**: System MUST implement recommendation engine with multi-provider discovery and explicit scoring contracts.
- **FR-019**: System MUST implement SponsorBlock integration for segment skipping.
- **FR-020**: System MUST implement Listen Together LAN synchronization prototype.
- **FR-021**: System MUST enforce UI thread invariants: no blocking I/O, all UI updates via `Clock.schedule_once`.
- **FR-022**: System MUST enforce hidden overlays use `disabled: True`, not just transparency.
- **FR-023**: System MUST enforce explicit bar heights (`dp(80)` bottom nav, `dp(72)` playback bar).
- **FR-024**: System MUST guard all numeric casts with `_safe_int` (no bare `int(...)` on scraped/DB metadata).
- **FR-025**: System MUST implement lazy loading for heavy dependencies (SciPy, yt-dlp, Android modules).

### Key Entities

- **Track**: Represents a playable audio item with metadata (title, artist, album, duration, artwork URL, source provider, stream URL, lyrics).
- **Playlist**: Ordered collection of tracks with persistence, supporting import from Spotify.
- **UserProfile**: Listener features for recommendations (genre affinity, recency, skip patterns, mood context).
- **AudioSession**: Playback state snapshot (queue, position, shuffle, repeat, EQ settings) for Android lifecycle restoration.
- **LyricsData**: Parsed LRC structure with line-level and word-level timestamps for synchronized display.
- **EQProfile**: 10-band parametric EQ configuration with optional AutoEq headphone correction curve.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Cold start to interactive Home screen completes within regression baseline on reference device.
- **SC-002**: Per-screen first frame renders without synchronous DB/cache scans on UI thread.
- **SC-003**: Audio playback starts within 2 seconds for cached tracks, 5 seconds for streamed tracks on 4G.
- **SC-004**: Memory after 1 hour continuous playback shows no monotonic leak trend (>50MB growth).
- **SC-005**: 95% of track searches return results in under 3 seconds.
- **SC-006**: Lyrics synchronization latency remains under 100ms from audio position to visual highlight.
- **SC-007**: APK size delta per feature justified in PR if exceeding threshold.
- **SC-008**: 4-tier verification passes: Unit → Integration/Headless → Device → Performance.
- **SC-009**: Zero bare `int(...)` casts on external metadata in production code paths.
- **SC-010**: All headless tests pass in CI (`ubuntu-22.04`); device tests pass on physical Android.

## Assumptions

- Target platform: Android API 21–33 (min SDK 21, target SDK 33); desktop preview on Windows/Linux/macOS.
- Python 3.13 with Kivy 2.x and KivyMD 2.0 API (`MDButton`/`MDButtonText`, `style="text"`).
- ffmpeg available on PATH for desktop audio decoding.
- Network connectivity for streaming providers; offline mode for local library only.
- JioSaavn API accessible; YouTube extraction via yt-dlp with PO-token support; Spotify metadata via public endpoints.
- Android build requires Linux/WSL with Buildozer; custom recipes for kivymd/materialyoucolor.
- Telemetry HTTP server is LAN/ADB only, token-protected; never exposed publicly.
- Dynamic theming uses artwork colors debounced to avoid UI thread jank.
- Single UI mode (mobile-only); no desktop mode, classic theme, or `ui_mode` branching.
- All verification follows mandatory change process: Research → Plan → Code → Unit Tests → Deploy → Physical Test (optional) → Repeat.