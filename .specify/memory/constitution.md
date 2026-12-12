# Melodify Project Constitution

## Core Principles

### 1. Architecture Invariants
- **Single Entry Point**: `main.py` is a ~512-line delegating shell only. Business logic lives in `app_core/` coordinators.
- **MVC + Coordinators**: `bootstrap.py`, `state.py`, `service_container.py`, `lifecycle.py`, `navigation_coordinator.py`, `settings_coordinator.py`, `playback_ui_coordinator.py`, `lyrics_coordinator.py`, `playlist_options_coordinator.py`, `catalog_coordinator.py`, `search_coordinator.py`
- **Screen Management**: `LazyScreenManager` instantiates screens on first visit from `views/screens/` (21 screens)
- **KV Loading**: `views/main.kv` includes 21 screen `.kv` files via `#:include`

### 2. Threading & UI Invariants (GEMINI.md §6-§13)
- **NEVER block the Kivy UI thread** — marshal with `Clock.schedule_once`
- **Hidden overlays** must be `disabled: True`, not just transparent
- **Explicit bar heights**: `dp(80)` / `dp(72)`, no `minimum_height`
- **Centering**: `adaptive_size: True` for centering controls
- **Nested scrolling**: Use `DirectionalHorizontalScrollMixin`
- **Debounced theming**: Dynamic palette from artwork (heavy, debounce per §10)
- **State layer reset**: Clear `_state`/`state_layer_color` on touch-up and off-widget move

### 3. Data & Persistence
- **SQLite**: WAL mode + single-writer `DatabaseWorker` (daemon thread)
- **Pragmas**: `foreign_keys = ON`, `synchronous = NORMAL`, `busy_timeout = 5000`
- **Thread-local WAL read connections** for UI threads
- **Optimistic write-through caches** on UI threads
- **DB path**: Desktop = `Melodify/music_app.db`, Android = `user_data_dir`
- **TrackModel**: Must keep `from_dict()`/`to_dict()` for thread/DB serialization

### 4. Audio Pipeline
- **Desktop**: `decoder_manager.py` -> `dsp_pipeline.py` -> `audio_output.py`
- **Android**: `AndroidAudioEffectBridge` (SoundPool/SoundLoader path)
- **Progressive caching**: `buffer_manager.py`
- **Hardened extraction**: `youtube_extractor.py`
- **DSP imports**: Lazy/optional (no `scipy.signal` at module load — costs ~2.5s)

### 5. Android Integration
- **MediaSession**: `android_src/org/shivam/music/MediaSessionBridge.java`
- **Foreground service**: `service/main.py` (p4a `foreground`)
- **Permissions**: `INTERNET`, `ACCESS_NETWORK_STATE`, `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_MEDIA_PLAYBACK`, `WAKE_LOCK`, `POST_NOTIFICATIONS`, `READ/WRITE_EXTERNAL_STORAGE`, `READ_MEDIA_AUDIO`, `VIBRATE`, `BLUETOOTH_CONNECT`
- **Build**: `buildozer android debug` (Linux/WSL only)

### 6. Verification Standards (4-Tier)
1. **Unit** — Targeted, fast, local (ruff + single test file)
2. **Integration/Headless** — `KIVY_HEADLESS=1` mocked passes (CI only)
3. **Device** — Real device: taps, glyphs, ripple, scroll feel, frame pacing, audio/DSP, Android lifecycle
4. **Performance Telemetry** — Bounded metrics, structured events, trace IDs

**Critical Rule**: NEVER run large test suites locally on i3/Windows. Push to GitHub Actions CI (`ubuntu-22.04`).

### 7. Change Process (Mandatory)
1. **Research** — Read `docs/kb/INDEX.md`, `DECISIONS.md`, `OPEN_ITEMS.md`, vendored API docs
2. **Plan & Record Intent** — Scope, files, rationale (`Why`), risks, verification, rollback in `OPEN_ITEMS.md` / `DECISIONS.md`
3. **Code** — Small increments, respect architecture, don't grow `main.py`
4. **Unit Tests** — Add/update headless tests, run `ruff` + targeted test locally, push for CI
5. **Deployment** — Auto-sync KB via `tools/kb_sync.py` + `.githooks/`, include `Why:` in commits
6. **Physical Testing** (optional) — Real device for touch, ripple, frame pacing, audio/DSP, fonts, Android lifecycle
7. **Repeat** — Feed findings back, converge one issue at a time

### 8. 8-Priority Execution Order
1. Audio/DSP pipeline
2. Progressive buffering
3. YouTube extraction resilience
4. Recommendation math & contracts
5. Dedicated SQLite DB Worker
6. Android native media lifecycle
7. Device & performance telemetry
8. Modularizing `main.py`

### 9. Recurring Failure Patterns (Standing Rules)
1. Never manually re-dispatch touches to grabbed child
2. `on_scroll_start` returning False blocks child taps
3. Don't re-check ancestor `ScrollView.collide_point()` in nested RV
4. KivyMD state layers need explicit reset
5. Filled `MDTextField` ignores custom fill colors when `theme_bg_color == "Primary"`
6. Global font changes flip-flop tofu — use dual-coverage face (NotoSansDevanagari)
7. Lazy imports need explicit warm-up in benchmarks
8. Headless geometry ≠ device proof
9. Buildozer debug signing key changes when `buildozer.spec` changes
10. Prefer one consolidated device pass over repeated APK builds
11. Single branded startup & lazy UI work (`OI-014`/`OI-017`/`DEC-021`)
12. Never combine `adaptive_height: True` with conditional `height:` in KV
13. Guard all external/DB numeric casts
14. Run all tests in parallel + maintain 4-method coverage
15. Never trust PowerShell `>` redirection for binary ADB screencaps
16. Verify KivyMD properties & Canvas primitives empirically
17. Offload ALL large test suites to GitHub Actions CI only

### 10. Dual-Agent Sync (Antigravity <-> OpenCode)
- Shared `tools/peer_bridge/mcp_stdio.py`
- Local state: `~/.gemini/melodify_peer_bridge/`
- Call `sync_status()` at session start
- Claim files with `claim_workspace()` before editing
- Hand off with `publish_handoff()` before switching/stopping

### 11. Living Knowledge Base (`docs/kb/`)
- `INDEX.md` — Entry point
- `ARCHITECTURE.md` — System boundaries + AST map
- `DECISIONS.md` — Consolidated decisions (DEC-001+)
- `OPEN_ITEMS.md` — Single backlog & 4-tier verification board
- `CHANGELOG.md` + `changelog.jsonl` — Append-only commit log
- `ARCHIVE_INDEX.md` — SHA-256 index of historical reports

Auto-synced via `.githooks/pre-commit`, `.githooks/commit-msg`, `publish_handoff()`.