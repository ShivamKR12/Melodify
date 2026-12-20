# Melodify - Review handoff

**Updated:** 2026-12-20 | **Snapshot target:** `0.1.24` (`buildozer.spec` unchanged since 2026-12-08) **plus post-`v0.1.24` changes through `a72ea46` and OI-070 fix (`aa7295d`, device evidence 2026-12-20)**
**Branch / HEAD:** branch `feat/telemetry-events-oi048-reverify` @ `aa7295d` (includes OI-070 fix; pushed). This package refresh also includes post-fix device evidence `device_pass_20261220_oi070_postfix`.
**Last device-tested device:** Samsung Galaxy A17 5G (`SM_A176B`, serial `RZCY91AQGKW`; KB records Android 17 / SDK 37, arm64-v8a, Mali-G68, 1080x2340 @450 dpi).
**CI & Releases:** `.github/workflows/test.yml` (63-suite parallel headless battery + pytest + mutation + UI interaction benchmark), `.github/workflows/mutation-*.yml` (6 full-app `mutmut` AST mutation shards covering 59 modules), and `.github/workflows/build.yml` (Android APK). Latest green runs on `a72ea46`: Test CI [`49750504080`](https://github.com/ShivamKR12/Melodify/actions/runs/49750504080) and Build APK [`49750495845`](https://github.com/ShivamKR12/Melodify/actions/runs/49750495845).

This package is for a **debug-stage** app. Canonical identity is **Melodify**, package `org.shivam.music.melodify`, artifact `melodify-<version>-arm64-v8a-debug.apk`. The `02_Source_Code/KivyMusicApp/` folder name is preserved for archive path continuity, while its contents now mirror the latest working-tree source tree (353 tracked files, including tests, tools, specs, workflows, rules/skills, `docs/api`, `docs/archive`, `docs/kb`, `docs/planning`, and `docs/performance` Markdown/JSON reports). Live engineering history is in `docs/kb/` (copied verbatim to `01_Project_Overview/kb/`).

All package edits from this refresh are **uncommitted / unpushed**. `graphify-out/` was not copied or modified.

## Package map

| Folder | What is inside |
|---|---|
| `01_Project_Overview/` | Architecture, feature status, changelog, known issues, current `AGENTS.md` snapshot (`Engineering_Rules.md`), and the full living KB (`kb/` incl. `CAPABILITIES.md`) |
| `02_Source_Code/KivyMusicApp/` | Latest working-tree snapshot (source, assets, tests, tools, specs, workflows, rules/skills, API/archive/KB docs, performance reports); refreshed `02_Source_Code/README.md` |
| `03_Environment/` | Host + CI + device environment, refreshed `pip_freeze.txt` (207 lines), `requirements.txt`, `requirements.lock.txt`, `buildozer.spec` |
| `04_Test_Results/` | CI 63-suite transcript (`Test_Execution_CI_2026-12-16_63suites.txt`), fresh local targeted verification (`Test_Execution_2026-12-17_targeted.txt`), device/test scenario summaries, preserved historical test logs |
| `05_Performance/` | Historical + new 2026-12-10 reports/raw JSON, CI interaction benchmark JSON, metric CSVs, `Perfetto_Traces/README.md` explaining where actual traces live |
| `06_Runtime_Evidence/` | Preserved historical device passes + curated `device_pass_20261216_wave5b/` (Wave 5b, 88 files incl. README and 5 probe correlation reports) + `device_pass_20261216_wave5_live_hunt/` (Wave 5 live hunt, 6 files) + index `README.md` |

## What changed since the 2026-12-08 `v0.1.24` package

### 2026-12-09..15 — pre-Wave platform fixes and audits
- **OI-026/OI-028/OI-029/OI-030/OI-031/OI-032/OI-034/OI-035:** script-aware dynamic text (`utils/script_text.py`), clean default player gradient (`test_animated_bg_default.py` 5/5, Device-Verified), zero-jank transitions with Perfetto before/after (`PERFETTO_ANALYSIS_20261210_OI029.md`, `FULL_SCREEN_TRANSITION_REPORT_20261210.md`, CPU-to-GPU offloading research), Material icon-font presplash (`assets/presplash.png`), async DB reads + idle prewarming (`OI-031` device pass: `15.24/15.17/14.55 ms`, `cold_build=False`), playlist async population (`OI-032`), mocked-JNI `AudioEffect` suite (`16/16`), Listen Together loopback protocol suite (`13/13`).
- **OI-027 / DEC-035:** foreground service now stops reliably when the app is swiped from recents (file-path mismatch fixed).
- **OI-047..OI-058:** ten user-reported regressions addressed (script/gesture/queue/system-bar groups), followed by SM-A176B audit verification recorded in `DEC-046` (`7a91360`), with remaining gaps honestly noted (HarfBuzz pre-base `ि` ordering on SDL2, BT headset double-tap untested, lock-screen Now Bar unverified).
- **Tooling & specs:** Spec Kit baseline + Android media/audio + performance specs (`specs/`), capability registry (`docs/kb/CAPABILITIES.md`, `tools/check_capabilities.py`), peer-bridge claim protocol + quiet watchdog, graphify skill/plugin, 6 mutmut shard workflows, `tools/kb_sync.py` (`check-rules` AGENTS/GEMINI parity checks).

### 2026-12-15..16 — Waves 1–5 on `SM_A176B`
- **Wave 1 (`32b75cf`, DEC-047, OI-059..OI-063):** cold-start black gap + dead Search nav (`app_core/early_startup.py` early edge-to-edge theme read, nav shell enabled on `splash_completed`, no synchronous `refresh_library_data()`), Search pill state layer geometry, split status/nav bar bridge (`SystemUiBridge.applyEdgeToEdgeSplit`), modal sheet lifecycle registry (`app_core/sheets.py`), and background→resume recovery.
- **Wave 2 (`fae5108`, DEC-048, OI-064/OI-065):** two-plane telemetry (`services/platform_log_bridge.py`, `services/android_system_state.py`, `tools/android_dumpsys.py`, `tools/system_state_probe.py`) and deterministic zero-token regression hunter (`tools/continuous_bug_hunter.py`, 6 detectors).
- **Wave 3 (`234e688` + `c9e3485`, DEC-049):** device-caught fixes for idle animation CPU/FPS spin (`MarqueeLabel`/`ShimmerLoading`/`YouTubeLoadingCircle` visibility gating), IME bar icon polarity (`WindowInsetsController` appearance), BugHunter calibration/speed, and device-pass event polling.
- **Wave 4 (`aff9b43`, DEC-049):** verified on device; exposed Wave 5 items (IME pan black band, paused 30 Hz render spin, eager prewarm memory bloat, M3 ripple residue, SleeveFan 1-frame lag).
- **Wave 5 (`d410fbb`, DEC-050, OI-067..OI-069):** `SOFT_INPUT_ADJUST_NOTHING` + `decor.invalidate()` + `softinput_mode="below_target"` + hint clearing; `AudioEngine.pause()` unschedules `_update` and paused `_update()` suppresses `on_time_update`; `start_idle_prewarming()` gated behind `MELODIFY_EAGER_PREWARM=1`; `_UiRunnable` `runOnUiThread` for `android_system_state`; complete M3 ripple cleanup; synchronous `SleeveFanWidget` rebuilds; device-pass CLI/settle fixes. Headless `test_wave5_regressions.py` 8/8.
- **`a72ea46`:** SDLThread stall-stack watchdog + `Window.parent` guard (`services/activity_telemetry.py`, `app_core/lifecycle.py`, `app_core/bootstrap.py`, `tests/test_wave5_regressions.py`).

### Uncommitted working tree — OI-070 / DEC-051 freeze fix
- **Root cause:** `views/screens.py:dispatch_recycled_row_tap` called `screen.walk()` with Kivy's default `restrict=False`, yielding candidates outside the screen subtree; `_hidden_in_tree(view, screen)` then walked an off-root parent chain (Kivy `Window.parent is Window`) forever, freezing the SDLThread on touch-up. `a72ea46`'s watchdog exposed 5–35 s stalls at `_hidden_in_tree`.
- **Fix (uncommitted):** `screen.walk(restrict=True)` + visited-id/self-parent cycle guards in `_hidden_in_tree`; regression tests for self-parent termination and out-of-subtree isolation; fake `walk()` mocks updated in fuzz/Hypothesis tests; KB updated (`OI-070`, `DEC-051`).
- **Status:** `ruff check .` PASS; `tests/test_screen_touch_fallback.py` 14/14 PASS; `tests/test_fuzz_property_based.py` 1,230/1,230 PASS; KB parity and capability checks PASS (see `04_Test_Results/Test_Execution_2026-12-17_targeted.txt`). **This fix is NOT in the latest APK and is not device-verified yet**; full CI/pytest/Hypothesis runs are deferred to GitHub Actions (last CI on committed `a72ea46` predates the uncommitted fix).

## Verification by tier

| Tier | Status | Evidence |
|---|---|---|
| Static & targeted | **Verified (local, 2026-12-17)** | `ruff check .` 0 errors; `test_screen_touch_fallback.py` 14/14; `test_fuzz_property_based.py` 1,230/1,230; `tools/kb_sync.py check-rules` OK (5 shared skills); `tools/check_capabilities.py` PASS (6 skills / 4 agents / 2 commands / 1 plugin / 3 rules). Transcript in `04_Test_Results/Test_Execution_2026-12-17_targeted.txt` |
| CI Integration / Headless | **Verified on `a72ea46`** | GitHub Actions Test CI `49750504080` PASS: **63/63 suites**, wall time 54.24 s, workers=4, Python 3.11.18; copied to `04_Test_Results/Test_Execution_CI_2026-12-16_63suites.txt`. Includes 1,230-vector fuzz, Hypothesis, pytest, KB/capability/peer-bridge checks. CI artifact also carries `ui_interactions_20261216_ci_check.json` (`app_ready=590.89 ms`, 12 interactions all `ok`) now in `05_Performance/` |
| CI Android build | **Verified on `a72ea46`** | Build APK `49750495845` PASS: `melodify-0.1.24-arm64-v8a-debug.apk`, `31,885,304` bytes, SHA-256 `D5A4B6104E1C0EF12E7687F7D67A568841394F6DA0906C78AD767AB05CF03936`; metadata in `06_Runtime_Evidence/device_pass_20261216_wave5b/APK_BUILD_METADATA.json`. Built from committed `a72ea46`; excludes uncommitted OI-070 fix |
| Physical Device (`SM_A176B`) | **Wave 5b pass captured on pre-OI-070 APK; OI-070 device verification pending** | Wave 5b (`2026-12-16`, `docs/device_pass/20261216_wave5b_verified/`, curated copy in `06_Runtime_Evidence/device_pass_20261216_wave5b/`): 10/10 device-pass checks true — `am_start_W` COLD `TotalTime 417 ms`, `home_visible_ms=10830.4`, `switch_to_search_ms=564.7`, `switch_to_library_ms=789.2`, `switch_to_home_ms=567.7`, all 4 Home cards observed, `swipe_dismiss_events=["mini_player_dismiss"]`, `sheet_back_touch_restored=true`, `library_favorites_after_sheet=true`. 2 `main_thread_stall` events recorded (2.62 s and 2.69 s) and no `metrics.jsonl` or `dumpsys gfxinfo` files were saved in this pass (`dumpsys meminfo` exists only inside probe captures). Wave 5 live hunt (`hunt_20261216_132756`) produced 3 findings (0 critical, 1 major = 12 janky frames, 2 minor = nav-left icon contrast 2.73 and 4 px search-pill asymmetry), bar-decoupling 0 failures, 0 touch/ANR, 0 logcat stalls, 0 black frames, glyph audit 0/53 missing. Earlier Wave 3/4 device passes remain in repo/KB. **Do not treat Wave 5b as proof of the uncommitted OI-070 fix or as complete closure of OI-066/068/069.** |
| Performance Telemetry | **Desktop + Android Perfetto reports Verified; Wave 5b lacks fresh gfxinfo/metrics** | `05_Performance/PERFETTO_ANALYSIS_20261206.md` (`home_first_frame=22.758 ms`, `first_tap=6.392 ms`), `PERFETTO_ANALYSIS_20261210_OI029.md`, `FULL_SCREEN_TRANSITION_REPORT_20261210.md`, `CPU_TO_GPU_OFFLOADING_RESEARCH_20261210.md`, `raw_new_20261210_full_{matrix,pass}.json`; CI interaction benchmark `ui_interactions_20261216_ci_check.json`; Perfetto binary traces remain in repo `docs/performance/` (not bundled here; see `Perfetto_Traces/README.md`) |

## Evidence mapping vs Living KB (`01_Project_Overview/kb/OPEN_ITEMS.md`)

The KB snapshot is copied verbatim from the working tree (2026-12-17) and still labels several Wave 5 rows "pending" because explicit closure was not recorded before this package refresh. Use this mapping when reviewing:

- **OI-062 (sheet touch freeze):** Wave 5b recorded `sheet_back_touch_restored=true` and `library_favorites_after_sheet=true`, with screenshots `10_sheet_track_options_open.png` → `10_sheet_track_options_closed.png` → `10_library_favorites_after_sheet.png`. Device evidence exists; KB row still says "Pending Wave 5".
- **OI-064 (platform/Android state capture):** Wave 5b `platform.jsonl` probes show real `bar_policy` / `window_focus` / `ime` on non-periodic triggers (`bar_policy_change`, `lifecycle_app_start`, `inset_change`); periodic snapshots intentionally report `{"skipped":"periodic_no_ui"}`. Search IME probes show `focus.class="DummyEdit"`, `ime.is_active=true`, `light_status_icons=true`, status bar `#FFFAFAFA`. KB row still says pending explicit run confirmation.
- **OI-067 (IME top band + hint):** Wave 5b `06_search_focused.png` / `06_search_typed.png` top-band pixels at `(540,10..110)` are `#FAFAFA` (no black band), with `ime.is_active=true` and `DummyEdit` focus in telemetry. Caveat: Wave 5b APK predates OI-070 and suffers two stalls, so explicit visual sign-off remains open in KB.
- **OI-063 (resume recovery):** Wave 5b logged `app_on_pause` → `app_on_resume` → `app_on_resume_repaint {"recycled": 66}` with `07_after_resume.png` / `07_resume_settled.png`; consistent with Wave 4 Device-Verified closure.
- **OI-066/OI-068/OI-069 (idle spin, paused render spin, lazy prewarm, M3 ripple, SleeveFan):** code + headless tests pass; Wave 5b did not save `metrics.jsonl` or `dumpsys gfxinfo` in the pass folder (probe folders contain `dumpsys_meminfo.txt` only), so the 0-frames/RSS claims are not re-proven by 5b. Live hunt round 0 (`gfxinfo_0.txt`) captured `gfxinfo_jank=12` on Home. Keep as implemented/headless-verified with device re-measure pending.
- **OI-070 (SDLThread tap freeze):** headless-only fix; not in APK `a72ea46`; device verification pending.
- **Wave 5b stalls (pre-fix):** `sdl_watchdog main_thread_stall 2.62 s` at `2026-12-16T08:16:22.334643Z` (stack: RecycleView `refresh_views`/`refresh_view_attrs` → `services/activity_telemetry.py` `record` → `uuid4`) and `2.69 s` at `2026-12-16T08:18:00.259990Z` in `system_state_probe_library_sheet` (stack tail `kivy/core/window/__init__.py:1676 in on_draw`). Neither stack shows `_hidden_in_tree`; they are separate pre-OI-070 stalls and are not evidence that OI-070 is fixed. Logcat scan found no `main_thread_stall`, `ANR`, `FATAL EXCEPTION`, or `Traceback`.

## Remaining open items (honest ledger)

- **OI-070 uncommitted fix:** commit/push, let CI run, rebuild APK, and run a device tap pass confirming the SDLThread stall watchdog stays silent; desktop `py main.py` tap check also pending per KB.
- **Wave 5b gaps:** pre-OI-070 APK; 2 `main_thread_stall` events; no `metrics.jsonl` or `dumpsys gfxinfo` in the pass (`dumpsys_meminfo.txt` exists only in probe folders); `home_visible_ms=10830.4` is high and should be compared against Wave 4/3 baselines; KB Wave 5 rows remain pending explicit closure.
- **Wave 5 live hunt minor/major findings:** 12 janky frames (major per hunter threshold), nav-left icon contrast ratio 2.73 (<3.0), search-pill asymmetry 4 px (>2 px); investigate on next pass.
- **Long-standing unverified areas:** Android progressive packet streaming (Android still downloads before playback), long-session memory profiling, physical Bluetooth/headset double-tap and lock-screen Now Bar UI, exotic script glyphs beyond bundled Latin+Devanagari, real network interruption/audio-focus call scenarios (`04_Test_Results/Real_World_Scenarios.md`), Windows host MITM proxy quirk (`OI-005`, host-only).
- **Archive:** No zip archive is included inside `Review_Package/`; the previous package was archived externally as `Melodify_Review_Package_v0.1.24_20261208.zip`. Latest tagged GitHub Release remains `v0.1.23` (`47870994146`, `31.74 MB` APK); `v0.1.24` APK is a CI branch artifact (`49750495845`).

## Environments

- Windows 11 (build 10.0.26300), Python 3.13.3, pip 25.3, Kivy 2.3.1, KivyMD 2.0.0, ffpyplayer 4.5.4, SDL2/GLEW/Angle; `ruff` clean.
- CI: ubuntu-22.04, Python 3.11.18, Temurin JDK 17, Buildozer 1.5.0, API 33 / min 21 / NDK API 21, 63-suite parallel battery (4 workers) + 6 mutmut shards.
- Device: Samsung `SM_A176B` (`RZCY91AQGKW`), Android 17 / SDK 37, arm64-v8a, Mali-G68, 1080x2340 @450 dpi.
