# Changelog — recent engineering history

Complete Conventional Commit history is available via `git log`. This is the review-relevant subset (newest first).

| Commit | Date | Change |
|---|---|---|
| `OI-024` (`285266d` + merge) | 2026-12-08 | `qa(ci,fuzz,mutation)`: add `ruff` gate (`pyproject.toml` + fixed `8` `F821` bugs + lint cleanup), add unbounded `hypothesis` suite (`test_hypothesis_properties.py` across all 7 app layers — caught & fixed `normalize_text` `'U¨'` NFKC bug, `is_podcast_item`/`TrackModel._safe_int` `inf` `OverflowError`, `redact_sensitive_text` `Bearer` leak, `PlayerController.seek` negative clamp), remove single-file/2-test caps on `mutmut` (now all 53 files across 6 packages via `.github/workflows/mutation.yml` + `tests/conftest.py` isolation that fixed `ActivityTelemetry.stop()` Window hook/UD leak), split offline `test_provider_contracts.py` from live `MELODIFY_LIVE_PROVIDER_TESTS=1`, expand `run_mutation_tests.py` (`18 -> 24` mutants, `24/24` killed), bump `buildozer.spec` `0.1.24`, and merge to `main` |
| `5bedec4` (`OI-023`) | 2026-12-07 | `fix(playback,android,telemetry,tests)`: fix Repeat Off/All/One state transitions & `set_custom_queue` duration sync, fix `MediaStore` `content://` fallback & `ContentResolver` playback path, add `AudioEngine._request_generation` guard, set HTTP telemetry opt-in/`127.0.0.1` + lazy toggle, and add 5 regression suites (`48` total suites) |
| `357d485` | 2026-12-07 | `docs(review)`: full `v0.1.23` `Review_Package` refresh across overview, env, test results & source reference |
| `4553829` (`v0.1.23`) | 2026-12-07 | `chore(release,kb,review)`: promote OI-022/DEC-028 to **Device-Verified ✅** (`SM_A176B`), bump `version = 0.1.23`, merge to `main`, CI `47870981503` green, Build `47870994146` published `Melodify v0.1.23` (`31.74 MB` APK) |
| `20aea7c` | 2026-12-07 | `docs(review)`: initial OI-022 screenshot archive (`06_Runtime_Evidence/device_pass_20261207_oi022{,_final}`) and dated `Review_Package` bundle |
| `0774892` | 2026-12-07 | `fix(ui)`: force parent `MDListItem` layout when `leading_container` initializes (OI-022) |
| `84bc7e2` | 2026-12-07 | `fix(home)`: opaque, top-pinned Home skeleton across tall viewports (OI-022) |
| `3563287` | 2026-12-07 | `fix(playback,ui)`: resolve Unknown Artist, title tofu, instrumental lyrics glyph, lyric sync drift & frame-1 silhouette (OI-022 / DEC-028) |
| `40d72be` | 2026-12-06 | `chore(release,kb,review)`: refresh Review_Package, close OI-002/007/012/014/021, bump `v0.1.22` |
| `94e8129` / `9f76303` / `a3cd875` | 2026-12-06 | offline noise filtering, two-pass mini-player dismiss, AppUnicodeFont across KivyMD 2.0 labels |
| `1e1a1a1` / `191ac3b` | 2026-12-06 | `v0.1.21` release and OI-004 Device-Verified Perfetto analysis |
| `432ba0c`–`e8e835b` | 2026-12-06 | OI-020 Search/DB overhaul; DEC-026 adaptive bitrate, LRU, keyset pagination, Perfetto; `v0.1.19`/`v0.1.20` releases |
| `003016d`/`df22000` | 2026-12-04 | library sub-screen tap routing, visible shimmer, nav gating, FAB polish; `v0.1.18` device pass |
| `c0a7034` | 2026-11-30 | `fix(ui)`: screen-level recycled-row tap fallback (device-unverified) |
| `a1d5af6` / `4f9c395` / `b5100af` | 2026-11-30 | iterative row-tap and search-pill fixes; tags `v0.1.10`–`v0.1.12` |
| `a9e8035` | 2026-11-30 | `fix(ui)`: restore library row/chip taps, precise scrolling, state-layer reset, Latin+Devanagari font, compilation filter, Spotify chip removal, JioSaavn badge, lyrics sync offset; tag `v0.1.9` |
| `2db05b1` | 2026-11-29 | `fix(android)`: use Roboto as default font, stop overriding font styles with Devanagari-only font (`v0.1.8`) |
| `c0a762e` | 2026-11-29 | `fix(android)`: font rendering, icon nav fallbacks (`v0.1.7`) |
| `e64048b` | 2026-11-29 | `fix(android)`: One UI media pill, tracklist crash, Unicode fonts, touch invariants (`v0.1.6`) |
| `4b8e0a7` | 2026-11-29 | `fix(player)`: headphone icon → quality dialog, Android SSL lyrics |
| `4f253d3` | 2026-11-27 | `chore(release)`: version 0.1.5 |
| `deec335` | 2026-11-27 | `docs(perf)`: refresh architecture, latency plan, verification |
| `18dca84` | 2026-11-27 | `fix(content)`: lyrics query rewrite, AI/tutorial filter, single-line queue rows |
| `fc09062` | 2026-11-27 | `fix(ui)`: stale ripple reset, FAB touch containment, rounded feedback |
| `ba7e94d` | 2026-11-27 | `perf(dsp)`: lazy `scipy.signal`, −3.1 s cold start |
| `dca68cc` | 2026-11-27 | `fix(ui)`: mini-player progress inset |
| `a82b1c7` | 2026-11-27 | `fix(ui)`: replace tofu emoji with Material icons |
| `fd69e81` | 2026-11-27 | `feat(lyrics)`: full-screen SimpMusic lyrics |
| `ca0b02f` | 2026-11-27 | `fix(ui)`: centered timeline, inline timestamps |
| `c1ca328` | 2026-11-27 | `fix(android)`: MediaSession callback on MainLooper, artwork token sync |
| `7456773` | 2026-11-27 | `refactor(ui)`: remove classic theme and `ui_mode` switcher |
| `d9592aa` | 2026-11-27 | `feat(android)`: MediaStyle notification, Now Bar, MediaSession callback bridge |
| `c130ec3` | 2026-11-27 | `fix(android)`: native player priority, YouTube 403 tiers, pinned Search results |
| `979ec9c` | 2026-11-27 | `fix(android)`: MediaSession proxy crash, scoped-storage logger, DES thread safety |
| `8038d50` | 2026-11-27 | `feat(core)`: priorities 1–8 — audio DSP, buffering, extraction, recommendations, DB worker, Android lifecycle, telemetry, coordinator decomposition |
| `32efabc` | 2026-11-22 | `fix(ci)`: pin `requests`/`urllib3`, tag-only workflow |
| `a653d3d` | 2026-11-22 | `fix(ci)`: KivyMD p4a recipe, remove pycairo dependency |
| `18a406e` | 2026-11-20 | `ci(android)`: Buildozer + GitHub Actions APK build/release |
| `14cd553` | 2026-11-20 | `feat(app)`: SimpMusic parity redesigns, optimistic UI, latency work |
| `3fcb4fd` | 2026-11-17 | `feat(theming)`: dynamic palette extraction |
| `5e50e8c` | 2026-11-17 | `refactor(ui)`: revert to mobile-only mode |

Regression history: the `v0.1.6–v0.1.8` font changes deliberately changed the global font to Roboto to fix English tofu, which reintroduced Hindi tofu — resolved in `a9e8035` by bundling a single Latin+Devanagari face used only for mixed-script labels. The DSP lazy import in `ba7e94d` initially caused a CPU-telemetry failure because headless defaulted to the NumPy fallback; fixed by explicit SciPy warm-up in the telemetry test.
