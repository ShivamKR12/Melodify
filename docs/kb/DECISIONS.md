# Melodify — Decision, Root-Cause & Rationale Ledger

> Consolidated engineering memory replacing scattered per-task reports. Record **Why** a choice was made, what alternatives were rejected, and the standing invariant it created. Never delete historical entries; mark superseded decisions cleanly.

---

## Product Scope, Workspace & Architecture

### DEC-001 · Mobile-Only UI & SimpMusic M3 Expressive Parity
- **Status:** Active (`Milestones 1–4.9` migrated; classic/desktop branches deleted)
- **Why:** Desktop layout mode and Classic theme doubled KV/CSS maintenance and caused recurring layout bugs. `D:\SimpMusic` serves as the Material 3 Expressive baseline (`#FF4081` favorite pink, floating capsule MiniPlayer, full-screen synchronized lyrics rather than bottom sheet, M3 chips/cards).
- **Trade-off / Constraints:** Treat `360x640dp` as reference viewport while keeping containers constraint-based and scrollable for varied Android aspect ratios, cutouts, and font scaling. Never re-introduce `ui_mode` switchers.

### DEC-002 · Repo Split (`Music` -> `Melodify`) & Package Rename
- **Status:** Active (`2026-11-30`, commit history preserved via `git subtree split`)
- **Why:** `C:\Users\Shivam\Desktop\Music` held unrelated subprojects (`music_app/`, `app/`, `TKinter-music-player/`). Splitting into `C:\Users\Shivam\Desktop\Melodify` (`ShivamKR12/Melodify`, `org.shivam.music.melodify`, APK `melodify-<ver>-arm64-v8a-debug.apk`) isolates build context and history cleanly.
- **Kept intentionally:** Internal Python symbol `MusicApp(MDApp)` stays unchanged to avoid meaningless UI/test churn. `Desktop\Music` is frozen read-only archive.

### DEC-003 · Modular Coordinator Decomposition Over Monolith Growth
- **Status:** Active
- **Why:** `main.py` had grown into a hard-to-test monolith. Delegating business logic to 11 single-responsibility coordinators (`app_core/*`) keeps cold-start staging controllable and tests isolated.
- **Invariant:** Keep `main.py` ~500 lines (properties + thin forwarding only). Lazy-load heavy modules (`scipy.signal` in `dsp_pipeline.py` saved ~2.5s cold start; `yt_dlp` imported lazily in `fetch_youtube_metadata`). Telemetry benchmarks must warm SciPy explicitly before measuring DSP load.

---

## Audio, Providers, Database & Filtering

### DEC-004 · Multi-Source Providers & Honest Spotify Handling
- **Status:** Active
- **Why:** Spotify only exposes public metadata/oEmbed (no playable audio stream without DRM). Surfacing a Spotify filter in Search returned empty results and confused users.
- **Decision:** `spotify_provider.py` resolves track/playlist metadata only; audio resolves exclusively through `jiosaavn_provider.py` (320kbps AES/DES-decrypted AAC MP4, labeled `JioSaavn` with HD badge) or `youtube_provider.py` (`music_provider_router.py`).

### DEC-005 · Compilation & Content Gate (`>15 min`)
- **Status:** Active (`2026-11-30`)
- **Why:** 60–100 minute YouTube jukeboxes/compilations polluted Home shelves and regular track lists (71 tracks >60 min found in DB).
- **Decision:** `utils/content_filters.py` (`is_compilation()`, AI/tutorial filter) applies at all SQLite track reads and `SearchCoordinator` outputs. Offline audio durations read exact headers via `mutagen` rather than size estimates (fixing the 5:00 fallback bug).

### DEC-006 · WAL SQLite + Single-Writer `DatabaseWorker` & Lossless Unicode
- **Status:** Active (`Priority 5`, `models/db_worker.py`)
- **Why:** Synchronous SQLite writes under a global lock on the Kivy UI thread froze taps during background scans; aggressive text stripping dropped Hindi/Punjabi Devanagari/Gurmukhi matras (`\p{M}`).
- **Decision:** Use WAL mode + `PRAGMA foreign_keys = ON` + `busy_timeout = 5000` + dedicated daemon writer thread; update UI caches optimistically on main thread; preserve Unicode combining marks in `sanitize_text()`; register bundled `fonts/NotoSansDevanagari.ttf` (`AppUnicodeFont`) because Kivy SDL2 lacks Pango fallback (keeping global UI font Roboto so neither English nor Hindi flips into tofu squares).

### DEC-007 · PCM Audio Pipeline, `BufferManager` & Separate Desktop Transfer Trade-Off
- **Status:** Active (`Priorities 1–3`)
- **Why:** Kivy `SoundLoader` (`ffpyplayer.MediaPlayer`) has no FFmpeg filter API and Android builds exclude `ffpyplayer`. Opening growing `.part` files directly risked postprocessor corruption.
- **Decision:** Desktop uses explicit `decoder_manager` -> `dsp_pipeline` (10-band RBJ + correlated equal-power crossfade soft-limiter) -> `audio_output`; `BufferManager` separates Download Progress vs Playable Buffer vs Buffer Safety (`is_downloaded = True` only on atomic completion). Desktop keeps dual transfer (playback + cache) as a documented deliberate trade-off; `decoder_stalled` feeds `BufferManager.update_playhead()`. Stream URLs/PO-tokens are scrubbed from logs.

### DEC-008 · Native Android Lifecycle, API 33 Target & Scoped Storage
- **Status:** Implemented / Mock-JNI tested (`Priority 6`); physical APK verification open (`OI-003`)
- **Decision:** `service/main.py` foreground `MusicPlayback` service + `MediaSessionBridge.java` + `READ_MEDIA_AUDIO` (`MediaStore`). Foreground state verified via `ActivityManager.getRunningServices()`. Keep `targetSdk=33` for debug iterations so CI does not invalidate SDK caches; bump to 36 only for release.

---

## UI, Touch Routing, Animations & Performance

### DEC-009 · Touch Routing, `PreciseScrollEffect` & State-Layer Cleanup
- **Status:** Active (device re-verify pending `OI-001`/`OI-003`)
- **Why & Root Causes Fixed:**
  1. Never manually `child.dispatch('on_touch_up', touch)` from nested RVs: `touch.grab_current` is `None`, so `ButtonBehavior.on_release` never fires. Let EventLoop route grabs, and rely on `MDScreen` tap fallback in `views/screens.py` (currently hitting missing-arg P0 bug `OI-001` in v0.1.16!).
  2. `DirectionalHorizontalScrollMixin.on_scroll_start` must return `super` result (returning `False` makes `ScrollView.on_touch_down` early-return, killing child chips). Arbitrate vertically only in `on_scroll_move` (`|dy| > 1.1 * |dx|`).
  3. Do not re-check ancestor `ScrollView.collide_point()` inside nested RV (parent coords already transformed).
  4. Use `PreciseScrollEffect` (friction 1.0, velocity 0, no stretch) instead of KivyMD `StretchOverScrollStencil` (friction 0.015 caused severe overshoot).
  5. Clear KivyMD ripples/pressed states explicitly (`utils/interaction_state.py::clear_press_feedback()`); set `always_release=True`; `theme_bg_color: "Custom"` on pill `MDTextField`; `disabled: True` on hidden overlays (`mini_player`, `bottom_nav`) and `PassiveTrailingCheckbox`; explicit bar heights (`80dp`/`72dp`, never `minimum_height`); `adaptive_size: True` with `center_x: .5`.

### DEC-010 · Kivy 2.3.1 Graphics Primitives for Loading Effects & Frame Budget
- **Status:** Active (`2026-12-01`)
- **Why:** HTML demos used SVG `dash` and CSS `overflow: hidden` + gradients, which fail in Kivy (`Line` uses `dashes`/`dash_offset`/`dash_length`, not `dash`; `kivy.graphics.Scissor` is unavailable; `RenderContext` cannot bind directly to `Rectangle.texture`).
- **Decision:** Implement YouTube spinner via `Line(dashes=...)` and `ShimmerLoading` via `StencilView` + pre-baked `64x1` RGBA gradient `Texture.create()`. Reuse preallocated vertex buffers in `AnimatedBackground`; track 60/120/144 Hz frame budgets in `telemetry_service.py`; read Home DB off-thread in `CatalogCoordinator.prefetch_home_db_async()`; cache search history in memory and discard stale async search results.

---

## CI, Telemetry & Dual-Agent Coordination

### DEC-011 · CI Split Paths, Cache Keys, Explicit `CCACHE_DIR` & Buildozer Signing
- **Status:** Active (`97ab32b`)
- **Why:** After repo split, `./Melodify` paths failed CI and `android.skip_update = True` failed cold builds (`Aidl not found`). Hashing `version =` invalidated 4–6 GB SDK caches on every tag.
- **Decision:** Use root `.` paths in `buildozer.spec`, exclude non-runtime dirs (`tools`, `Review_Package`, `.agents`, `.opencode`), set `android.skip_update = False`, hash `buildozer.spec` **excluding** `version =` + `recipes/**`, split global `~/.buildozer` and per-run `.buildozer` caches, set explicit `CCACHE_DIR: /home/runner/.cache/ccache`, and use `setup-java@v5`. **Rule:** any `buildozer.spec` change rotates debug signing key -> Android installs require full `pm uninstall` (not `-k`).

### DEC-012 · Dual-Agent Sync (`Antigravity <-> OpenCode`), Proxy Bypass & Workspace Pinning
- **Status:** Active (`042205a`, `2239112`)
- **Why:** Running Antigravity and OpenCode concurrently risked edit collisions (`shivam/consolidated-device-pass`), quota-switch amnesia, proxy `HTTP 400` on loopback (`127.0.0.1`), Windows `.CMD` mangling multi-line `opencode run` args, and legacy `Music` chats (`3e0154f7`) overwriting `runtime.json`.
- **Decision:** `tools/peer_bridge/local_sync.py` adds exclusive/shared workspace leases, targeted local inbox (`to=`), read-only OpenCode SQLite inspection, `opencode.exe` direct invocation + SQLite model inference, `ProxyHandler({})` bypass, `pinned_project_id` (`99c5d05c-ba58-4348-bdd3-5dc9cd6b6147`), and structured `publish_handoff()`.

### DEC-013 · Unified Rules/Skills & Auto-Updating Living Knowledge Base
- **Status:** Active (`2026-12-02`, agreed by Antigravity & OpenCode)
- **Why:** Rules were fragmented (`GEMINI.md` wasn't auto-loaded by OpenCode; `.agents/rules/` wasn't auto-loaded by OpenCode; `.agents/skills/` was shared; dozens of per-fix `docs/planning/*` and `docs/performance/*` markdown reports went stale and wasted agent context).
- **Decision:**
  - `AGENTS.md` is canonical rules + process (with `GEMINI.md` & `.agents/rules/` checked by `tools/kb_sync.py`); `.agents/skills/*` is the single shared skill tree; `.opencode/` holds OpenCode-only agent/command shims.
  - Replace ad-hoc report files with `docs/kb/` (`INDEX.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `OPEN_ITEMS.md`, `CHANGELOG.md`/`changelog.jsonl`, `ARCHIVE_INDEX.md`), auto-updated via AST-only `tools/kb_sync.py`, fail-open `.githooks/{pre-commit,commit-msg}` (`core.hooksPath .githooks`), and `publish_handoff()`. Historical reports stay byte-identical under `docs/archive/` (`docs/api/` & `docs/performance/*.json` untouched).

### DEC-014 – Telemetry Capture Point: Window Gestures + Source-Level Domain Events
- **Status:** Active (`2026-12-02`, OI-008)
- **Why:** The device event log contained **zero** `user_action` rows. `_install_dispatch_hook()` assigned to `EventDispatcher.dispatch`, but `EventDispatcher` is a Cython extension type: the assignment raised, `except Exception: pass` hid it, and the hook reported itself as installed while capturing nothing. KV-only wrapping also missed controller-direct handlers, and domain changes (playback, settings, extraction) had no events at all.
- **Decision:**
  1. Capture gestures at the **Window** (`Window.bind(on_touch_down/move/up)`) – a pure-Python dispatcher that sees every pointer event regardless of widget class – and resolve the target widget once per gesture from the tree. Record `tap` / `long_press` / `swipe` with widget class/id/text/screen.
  2. Keep `install_app_action_hook()` for `app.<method>()` KV bindings (185 call sites) and instrument controller-direct `app.player_controller.<method>()` handlers **at source** (`INSTRUMENTED_CONTROLLER_METHODS`) so events carry domain meaning and are not double-counted by a wrapper.
  3. Emit implicit domain events from single choke points: `PlayerController` (playback/buffer/download/error), `models.database.set_setting` (all settings), `models.database` playlist/offline-resync helpers, `YouTubeExtractor` (cache/hit/fail), `MusicProviderRouter._timed_provider_call` (all provider calls), `LyricsService.fetch_lyrics_sync` (cache/remote/miss), and app lifecycle hooks.
  4. Never silently swallow hook installation failures again: `touch_hook_active` / `touch_hook_error` are exposed and written into the `app_on_start` event; `tests/test_telemetry_coverage.py` locks the KV handler census and asserts real tap/swipe/orphan-touch behavior.
