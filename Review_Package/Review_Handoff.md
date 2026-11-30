# KivyMusicApp — Review handoff

**Project version / commit:** source `c0a7034` on `origin/main` (2026-11-30). Last device-tested APK: **`v0.1.11`**; earlier device passes: v0.1.9, v0.1.10. No APK was built for `c0a7034` at the review deadline.

## Biggest changes since last review

- Decomposed the original ~5.4k-line `main.py` into a 526-line shell + 11 `app_core/` coordinators; WAL single-writer SQLite worker; full PCM/DSP/crossfade/buffering pipeline; hardened extraction; telemetry (`8038d50`).
- Android MediaSession/MediaStyle/Now Bar bridge and foreground service sources (`d9592aa`, `c1ca328`).
- Removed classic/desktop UI mode; full-screen SimpMusic lyrics; SimpMusic M3 styling.
- **This pass (`a9e8035`):** content-quality gate (AI, tutorials, >15-min compilations), restored library row/chip touches, precise non-kinetic scrolling, state-layer/highlight reset, bundled Latin+Devanagari font, lyrics timing-offset fix, Spotify search chip removal, JioSaavn badge correction, music-note default artwork.

## Issues fixed from the previous review

| Previous issue | Fix |
|---|---|
| Hour-long compilations in regulars | `utils/content_filters.py::is_compilation()` applied to DB reads + search; 500 → 331 tracks |
| Library rows/chips unresponsive | Restored Kivy grab dispatch in `EmbeddedRecycleView`; fixed `DirectionalHorizontalScrollMixin.on_scroll_start` swallowing taps |
| Scroll overshoot / self-scrolling | `PreciseScrollEffect` on all `MDScrollView`s |
| Highlight persists after touch-up | `reset_transient_feedback()` on touch-up/off-widget move + `always_release=True` |
| Hindi lyric tofu & sync drift | Bundled OFL Noto (Latin+Devanagari) as `AppUnicodeFont`; tracker adds timing offset |
| Spotify chip always empty | Chip removed; metadata/import path retained and documented |
| "320kbps HD" badge | Badge now "JioSaavn" + HD icon |
| Blue default artwork | Your 512×512 music-note `album_art.png` included |
| Headphone crash | `selected_audio_quality` binding fixed; dialog verified headlessly |

## Features still incomplete / unverified

- Row taps in the library remain device-unverified after the final screen-level fallback (`c0a7034`); screenshots of v0.1.9/v0.1.10/v0.1.11 are included.
- Perfetto trace, frame pacing on-device, battery/energy, long-session memory.
- Unstable-network, background playback, incoming-call, Bluetooth and process-termination scenarios.
- Foreground-service runtime activation (`foreground_service_active: false` in last probe).
- Callback-to-paint interaction harness; fully optimistic `play_selected_track()`.
- CJK/Cyrillic font fallback beyond the bundled Latin+Devanagari face.

## Current biggest technical concern

**Library row taps remain broken on the last device-tested APK (v0.1.11).** Chips work and the search pill is fixed (device-verified), but row taps required a screen-level fallback after v0.1.11 that has not been rebuilt/device-tested. Second concern: frame pacing — desktop p50 29.46 ms with 71.43% frames missed, device 2/5 janky frames, no Perfetto trace.

## Testing devices and environments

- Windows 11 (10.0.26300), Python 3.13.3, Kivy 2.3.1, KivyMD 2.0.0, ffpyplayer 4.5.4, SDL2 0.8.0 / GLEW 0.3.1 / Angle 0.4.0.
- CI: ubuntu-22.04, Python 3.11, Temurin JDK 17, Buildozer (unpinned), compile SDK 33 / min 21 / NDK API 21.
- Physical device: Samsung Galaxy A17 SM-A176B, Android 17 (SDK 37), arm64-v8a, Mali-G68, 1080×2340 @450 dpi. No emulator.
- Full details: `03_Environment/Environment_Info.md`.

## Performance results

- Cold start (headless, first line of code → app ready): 7,782.6 ms → **4,646.1 ms** after lazy SciPy (`import_main` 5,835.5 → 1,821.5 ms).
- DSP CPU with EQ+reverb: 0.44–1.43% in headless telemetry; desktop live telemetry 13.08% real-time load.
- Desktop live TTFA 112 ms; device launch probe 5,949.91 ms; device PSS 178,522 KB.
- Frame pacing: desktop p50 29.462 / p95 2,107.399 ms, 40/56 frames missed >16.67 ms; device 2/5 janky frames.
- Raw data: `05_Performance/*.csv` and `02_Source_Code/KivyMusicApp/docs/performance/*.json`.

## What would you like me to investigate first?

1. Re-establish the device connection and complete the v0.1.9 runtime probe (touch, scroll, search pill, Hindi lyrics) — highest value because it converts Partially verified → Verified.
2. Decide whether to build one final APK containing `c0a7034` (row taps) plus a UP NEXT close-button fix; both are device-reproduced blockers.
3. Capture a Perfetto trace of a stutter and attribute it to Python thread vs GPU vs texture upload; profile the 178 → 620 MB PSS growth.
4. Prove foreground-service/MediaSession activation on-device and run the background-playback scenario.
5. Run the unstable-network scenario to measure reconnect/rebuffer/recover behaviour.
