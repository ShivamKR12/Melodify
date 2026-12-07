# Environment Information — Melodify review package (`v0.1.23`, 2026-12-07)

Updated `2026-12-07` from the development host, `buildozer.spec` (`v0.1.23`), and GitHub Actions CI configuration. Values are measured unless explicitly marked **unknown** or **not installed**.

## Host / development environment

| Category | Exact value |
|---|---|
| Python | 3.13.3 (`tags/v3.13.3:6280bb5`, 64-bit AMD64, MSC v.1943) |
| pip | 25.3 |
| Operating system | Windows 11, build 10.0.26300 |
| Kivy | 2.3.1 |
| KivyMD | 2.0.0 |
| Text provider | sdl2 (no Pango / `font_context` support) |
| Window provider | sdl2 / OpenGL via Angle + GLEW |
| ffpyplayer | 4.5.4 |
| kivy_deps.sdl2 | 0.8.0 |
| kivy_deps.glew | 0.3.1 |
| kivy_deps.angle | 0.4.0 |
| Audio providers (desktop) | `audio_ffpyplayer`, `audio_sdl2` |
| Image providers (desktop) | `img_tex`, `img_dds`, `img_sdl2`, `img_pil`, `img_ffpyplayer` |
| Full pinned dependency list | `pip_freeze.txt` in this folder |

`requirements.txt` in the repository root uses minimum-version specifiers (`kivy>=2.3.0`, `kivymd>=1.1.1`, etc.) and is deliberately **not** a pinned lockfile. The Android build pins exact tested versions inside `buildozer.spec` (`kivy==2.3.1`, `kivymd==2.0.0`, `materialyoucolor==3.0.4`, `requests==2.32.5`, `urllib3==2.5.0`, `pillow==11.2.1`, `asynckivy==0.6.4`, `yt_dlp==2026.11.23`). This discrepancy is intentional (`01_Project_Overview/Known_Issues.md`).

## Android build environment

| Category | Value |
|---|---|
| Build host | GitHub Actions `ubuntu-22.04` (Windows host does not run Buildozer locally) |
| Build workflow | `.github/workflows/build.yml`, triggers on `v*` tags and manual dispatch |
| Test workflow | `.github/workflows/test.yml`, runs on push/PR (43 parallel suites + 18 mutants + latency benchmark) |
| CI Python | 3.11 (`actions/setup-python@v5`) |
| CI Java | Temurin JDK 17 (`actions/setup-java@v4`) |
| Buildozer | Pinned in `.github/workflows/build.yml` (`buildozer==1.5.0`) |
| python-for-android | `p4a.branch = master`, custom recipes under `./recipes` |
| Compile SDK (`android.api`) | 33 |
| Min SDK (`android.minapi`) | 21 |
| NDK API (`android.ndk_api`) | 21 |
| Target ABI built | arm64-v8a (`melodify-0.1.23-arm64-v8a-debug.apk`, `31,743,333` bytes) |
| Package id | `org.shivam.music.melodify` |

## Physical Android device used

```
Device:     Samsung Galaxy A17 5G (SM-A176B, serial RZCY91AQGKW)
Android:    16 / SDK 37
GPU:        ARM Mali-G68, OpenGL ES 3.2
Architecture: arm64-v8a (also supports armeabi-v7a, armeabi)
Display:    1080x2340, density 450
Audio:      AudioFlinger 48000 Hz, HAL frames 192/480/960
```

**Latest device verification (`2026-12-07`, `0774892` / `v0.1.23`):** All consolidated device passes (`v0.1.18`–`v0.1.23`) ran directly on `SM-A176B` (`RZCY91AQGKW`), confirming Perfetto frame timings (`home_first_frame=22.758ms`, `first_tap=6.392ms`, 60Hz cadence), clean `Offline Songs` isolation, `KivyMusicSession` + `MediaStyle` 5-action foreground service, `AndroidAudioFX` 5-band Equalizer, opaque top-pinned Frame-1 Home skeleton, YouTube artist resolution (`Sony Music India`, `7clouds`), Devanagari lyrics + `MDIcon` `music-note` instrumental markers, and immediate seek synchronization with `FINAL_LOGCAT_ERRORS=0`.

No emulator was used for device verification. No other physical devices were tested.
