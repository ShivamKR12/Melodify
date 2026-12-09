---
name: melodify-engineering-playbook
description: Standing operational playbook capturing Melodify's hard-learned Kivy/KivyMD, Android, performance, parallel testing, fuzzing, mutation testing, and dual-agent engineering guardrails. Always consult when building features, debugging regressions, optimizing startup/UI latency, running tests, or capturing Android device evidence.
---

# Melodify Engineering, Debugging & Verification Playbook

Standing rules distilled from real production/device incidents in Melodify (`AGENTS.md`, `GEMINI.md`, `DEC-001`..`DEC-022`, `OI-001`..`OI-018`). Apply these proactively on every task without waiting for user reminders.

---

## 1. UI, Touch Routing & Visual Loader Invariants

1. **Zero-Area + Disabled Hidden Overlays (`DEC-015` / `OI-009`):**
   - Setting `opacity: 0` or `disabled: True` alone does **NOT** stop Kivy's `Widget.on_touch_down` from consuming touches and leaving invisible dead zones.
   - Every hidden overlay (`home_loading_skeleton`, `mini_player`, `bottom_nav`, `player_buffering_badge`, `lyrics_loading_skeleton`, search clear buttons) **MUST** collapse its geometry (`size: (0, 0)` or `height: 0`) **AND** set `disabled: True`.
2. **Never Combine `adaptive_height: True` With Conditional `height:` (`OI-017`):**
   - In KivyMD 2.0, `adaptive_height: True` binds `height: self.minimum_height`, overriding `height: "24dp" if app.loading else 0` (`album.kv`, `podcasts.kv`).
   - Always use `size_hint_y: None` + explicit `height:` + `disabled:` on conditional rows/banners.
3. **Verify KivyMD 2.0 Properties Before Using Them (`DEC-016`):**
   - Kivy silently accepts unknown KV attributes (`MDButton` has no `adaptive_size`). Verify via `getattr(cls, prop, None)` in headless checks before relying on a property for sizing/hiding.
4. **Recycled-Row Tap Fallbacks & Coordinate Spaces (`DEC-009`, `DEC-015`, `OI-012`):**
   - Never manually `child.dispatch('on_touch_up', touch)` without `touch.grab_current` set.
   - Keep `dispatch_recycled_row_tap(screen, touch, start)` arity synced with `views/screens.py` callers.
   - Walk ancestors (`_hidden_in_tree`) rejecting `disabled`, `opacity <= 0`, `width <= 0`, or `height <= 0` containers (since hidden `RecycleView` children keep stale sizes!).
   - Always convert `screen.to_window(*start)` -> `candidate.parent.to_widget(win_x, win_y)` before `candidate.collide_point(...)`.
   - `_last_release_time` must use Kivy's clock (`touch.time_start`), stamped only when `touch.grab_current is self`.
5. **Kivy Canvas Arcs & Shimmer Performance (`DEC-010`, `OI-014`, `OI-017`):**
   - In `Line(circle=...)`, `dashes` expects pixel lengths, NOT degrees — never pass raw `280` into `dashes` or start at `dp(1)`. Sweep `(start_deg, end_deg)` arc bounds with circumference-scaled `dashes`.
   - `ShimmerLoading` must share cached `(64, 1)` gradient textures (`_SHIMMER_TEX_CACHE`) and stop `Animation` loops whenever hidden, disabled, detached, or inside a zero-sized ancestor.
6. **KV Event Handler Telemetry Census (`test_telemetry_coverage.py`):**
   - Whenever adding, removing, or modifying any `on_*:` line in `views/**/*.kv`, run `python tests/test_telemetry_coverage.py` and keep `CENSUS` / instrumentation synchronized.

---

## 2. Startup, Threading & Performance Discipline

1. **One Unified Loading Screen (`OI-017` / `DEC-021`):**
   - Keep Android `presplash.filename` (`assets/presplash.png`) + `android.presplash_color = #FAFAFC` aligned with the initial Light Home background.
   - Boot `views/main.kv` directly onto `current: "home"` with `home_loading = True` and `bottom_nav` hidden/disabled until Home data populates cleanly — never layer an unbranded black p4a presplash + a `SplashScreen` + Home shimmer + late nav bar flicker.
2. **Keep Cold Start & Tab Switches Off the Main Thread (`DEC-003`, `DEC-006`, `DEC-021`):**
   - Never `#:include` all 21 screen `.kv` files in `views/main.kv`; load secondary `.kv` files on demand via `LazyScreenManager._ensure_screen_kv_loaded()`.
   - Never run disk walks (`refresh_cache_size()`), SQLite queries (`refresh_library_data()`), network fetches, or heavy module imports (`scipy.signal`, `yt_dlp`) synchronously on the UI thread or during `__init__`.
   - Prewarm only high-frequency screens (`["player", "search", "library"]`) in short idle slots after Home renders — never loop 13 heavy screens every 1.5s.
   - Wait for `_play_file` handoff before clearing `AudioEngine` loading state so buffering UI never flickers off prematurely.
3. **Defensive External Data Parsing:**
   - Wrap numeric coercion of DB/JSON/scraped track fields (`duration`, `view_count`, `bitrate`, `track_number`) in safe parsers (`_safe_int` in `TrackModel.from_dict`, `is_podcast_item`) — third-party feeds frequently return `None` or non-numeric strings.

---

## 3. Mandatory 4-Method Parallel & CI Verification

1. **Run All Large Tests on GitHub Actions Only + Parallelize on CI:**
   - **Standing Rule:** On this i3 / Windows 11 Pro dev laptop, run only fast targeted checks (`ruff check`, single affected test file, `kb_sync.py check-rules`). **Never** run full `tests/run_all_tests.py --all`, unbounded `tests/test_hypothesis_properties.py`, full `pytest tests/`, `mutmut`, or long benchmarks locally unless explicitly requested — headless `ubuntu-22.04` GitHub Actions runners are far faster and use `fork`.
   - On CI (`ubuntu-22.04`), `.github/workflows/test.yml` executes `python -X utf8 tests/run_all_tests.py --workers 4 --all` (50+ suites + 24 targeted regression mutants with `MELODIFY_DB_PATH` + `NO_PROXY=127.0.0.1,localhost` isolation), in-process `pytest tests/`, and `benchmark_ui_interactions.py`; `.github/workflows/mutation.yml` runs unbounded `mutmut` across all 53 modules / 6 packages.
2. **Always Maintain All 4 Verification Methods:**
   - **Unit:** Pure algorithms (`recommendation_scoring`, LRC math, `content_filters`, `BufferManager`, DB sanitizer).
   - **Integration / Headless:** Widget geometry, zero hidden touch blockers (`test_hidden_touch_blockers_audit.py`), KV telemetry census, SQLite worker WAL/FK concurrency.
   - **Property-Based Fuzzing (`tests/test_fuzz_property_based.py`):** Seeded randomized & adversarial inputs across parsers, serializers, filters, redactors, and UI tap routing. Fix production crashes caught by fuzzing rather than weakening fuzz vectors!
   - **Mutation Testing (`tests/run_mutation_tests.py`):** Inject semantic mutants into isolated copies preloaded into `sys.modules` (so internal `sys.path.insert(0, ROOT)` inside standalone scripts cannot shadow mutants!). Demand **100% mutant kills**; any `SURVIVED` mutant reveals a real test gap to close immediately.
3. **GitHub Actions CI & Windows Proxy Handling (`OI-005`):**
   - Push verified commits (`git -c http.sslBackend=openssl push ...`) so [.github/workflows/test.yml](file:///c:/Users/Shivam/Desktop/Melodify/.github/workflows/test.yml) executes all parallel suites cleanly on `ubuntu-22.04`.
   - On Windows hosts with local HTTP proxies (`127.0.0.1:62080`), bypass loopback via `NO_PROXY=127.0.0.1,localhost` / `ProxyHandler({})` in test tooling without disabling TLS verification in production code.

---

## 4. Android Device Verification & Dual-Agent Sync (`OI-013`, `DEC-011`, `DEC-012`)

1. **ADB Screencap & Activity Integrity:**
   - **NEVER use PowerShell `>` redirection for `adb exec-out screencap -p`** (UTF-16 redirection turns PNGs into text). Always capture raw bytes via Python `subprocess`.
   - Always launch `org.kivy.android.PythonActivity` (never `.MainActivity`).
   - Inspect screenshots visually and cross-check `telemetry/events.jsonl` before reporting `Device-Verified`.
   - Modifying `buildozer.spec` rotates debug keys -> run `adb uninstall org.shivam.music.melodify` before reinstalling.
2. **4-Tier Honesty Contract (`GEMINI.md` §20):**
   - Strictly distinguish **Designed**, **Implemented**, **Headless-Verified**, and **Device-Verified**; explicitly state `"physical testing not performed"` when no device is connected.
3. **Dual-Agent Coordination & KB Sync:**
   - Start with `sync_status()` -> `claim_workspace()` before editing; finish with `python tools/kb_sync.py sync`, `python tools/kb_sync.py check-rules`, `publish_handoff()`, and `release_workspace()`.
   - Include a `Why:` trailer in commit messages so `.githooks/commit-msg` records rationale into `docs/kb/CHANGELOG.md`.
