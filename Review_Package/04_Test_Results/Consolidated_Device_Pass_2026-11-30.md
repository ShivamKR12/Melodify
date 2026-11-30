# Consolidated device pass — SM-A176B, v0.1.11 (2026-11-30)

APK: `kivymusicapp-0.1.11-arm64-v8a-debug.apk`, `versionName=0.1.11`, installed after full `pm uninstall`. Cold launches measured with `am start -W -n org.shivam.music.kivymusicapp/org.kivy.android.PythonActivity`: 432 ms and 498 ms (activity start only, not app-ready).

Screenshots are tagged `final_v0111_*.png` in `06_Runtime_Evidence/Screenshots/`; raw logcat in `06_Runtime_Evidence/Application_Logs/android_final_logcat.txt`.

| Check | Result | Evidence |
|---|---|---|
| Cold launch / no crash | Verified | `final_v0111_home.png`, launch times 432/498 ms, no fatal traceback |
| Search pill shape and inline clear X | Verified (v0.1.10/v0.1.11) | `v0110_search.png`, `final_v0111_search_typing.png` |
| Spotify filter chip absent | Verified | `final_v0111_search_results.png` shows only All Sources / JioSaavn / YouTube |
| JioSaavn badge text + HD icon | Verified | `final_v0111_search_results.png` — "JioSaavn" with HD square, no "320kbps HD" |
| YouTube badge + logo | Verified | same screenshot |
| Live search with `on_text` + Enter | Verified | 15 real results for "Gehraiyaan" |
| Tapping a search result starts playback | Verified | `final_v0111_player.png` — Gehraiyaan by Seedhe Maut playing at 00:02 |
| Headphone icon → quality dialog | Verified | `final_v0111_quality_dialog.png`; no delayed crash |
| Full-screen lyrics load and centre | Verified | `final_v0111_lyrics.png` — active line centred and highlighted |
| Devanagari glyphs in "Gehraiyaan" lyrics | Not applicable / not verified | Returned lyrics are romanised Latin; no tofu visible, but no Devanagari line was present to test the bundled font |
| Lyrics sync | Partially verified | Active line advances with playhead (01:05 → 01:30 screenshots); audio-aligned accuracy not measured |
| UP NEXT sheet opens, single-line rows | Verified | `final_v0111_queue_sheet.png` — ellipsised single-line titles, artist visible, no tutorial row in top 5 |
| UP NEXT close X / hardware Back | **Not working** | Taps on X and `keyevent 4` did not dismiss; swipe-down from handle did dismiss (`final_v0111_after_sheet_swipe.png`) |
| Library chips (Library/Playlists/Songs) | Verified | Songs tab activated (`v019_chip_tap.png`) |
| Library FAB opens local-audio sheet without leaking touches to rows | Verified | `final_v0111_fab_sheet.png` — no row behind highlighted |
| Library song-row tap | **Still broken on v0.1.11** | `v0111_row_tap.png` — no playback. Source fix `c0a7034` (screen-level fallback) exists but no APK was built for it |
| Settings rows / AI toggle visible and default OFF | Verified | `final_v0111_settings_content.png` — "Show AI-generated songs" unchecked |
| Settings highlight reset after finger moves off row | Partially verified | `final_v0111_settings_highlight_test.png` — no obvious stuck row layer after off-widget release |
| Precise scroll stop (no glide) | Not verified | No frame-by-frame capture; `PreciseScrollEffect` installed in source |
| Haptics / icon pop / tab crossfade | Not verified on device | Headless suites only |
| Foreground service active | Not verified | No fresh `dumpsys` service check in this pass |

## Performance captured in this pass

- `dumpsys gfxinfo`: 6 frames rendered, 1 janky (16.67%, legacy 2/6 = 33.33%), p50 11 ms, p95 150 ms, p99 150 ms (`05_Performance/device_gfxinfo_v0111.txt`).
- `dumpsys meminfo`: TOTAL PSS 620,489 KB / RSS 714,818 KB after playback + lyrics + queue sheet (`05_Performance/device_meminfo_v0111.txt`). Earlier baseline probe was 178,522 KB; the increase is likely artwork/texture/cache growth but was not profiled over time.
- Headless master battery after final source changes: 28/28 passed in 186.85 s in the Melodify workspace (`Test_Execution.txt`).

## Decision on rebuild

No new APK was built in this pass. The two remaining deterministic user-visible defects (library row taps, UP NEXT close X/Back) have source-level fixes or diagnoses recorded, but per the review constraint only big changes justify another 15-minute CI build. Both are listed explicitly in `01_Project_Overview/Known_Issues.md` and `Review_Handoff.md`.
