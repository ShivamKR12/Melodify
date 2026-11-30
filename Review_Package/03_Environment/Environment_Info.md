# Environment Information — KivyMusicApp review package

Collected 2026-11-30 from the development host and CI configuration. Values are measured unless explicitly marked **unknown** or **not installed**.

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

`requirements.txt` in the repository root uses minimum-version specifiers (`kivy>=2.3.0`, `kivymd>=1.1.1`, etc.) and is deliberately **not** a pinned lockfile. The Android build pins versions inside `buildozer.spec` (`kivy==2.3.1`, `requests==2.32.5`, `urllib3==2.5.0`, `pillow==11.2.1`, `asynckivy==0.6.4`). This discrepancy is known technical debt — see `01_Project_Overview/Known_Issues.md`.

## Android build environment

| Category | Value |
|---|---|
| Build host | GitHub Actions `ubuntu-22.04` (Windows host cannot run Buildozer: WSL not installed) |
| Build workflow | `.github/workflows/build.yml`, triggers on `v*` tags and manual dispatch |
| CI Python | 3.11 (`actions/setup-python@v5`) |
| CI Java | Temurin JDK 17 (`actions/setup-java@v4`) |
| Buildozer | Installed in CI via `pip install "cython<3.0" buildozer` — **not pinned to an exact version** |
| python-for-android | Managed by Buildozer; exact version **not pinned / not recorded** |
| Compile SDK (`android.api`) | 33 |
| Min SDK (`android.minapi`) | 21 |
| NDK API (`android.ndk_api`) | 21 |
| Exact NDK release | **unknown** (Buildozer default for the cached toolchain) |
| Target ABI built | arm64-v8a (debug APK) |
| Package id | `org.shivam.music.kivymusicapp` |

## Physical Android device used

```
Device:     Samsung Galaxy A17 (SM-A176B, serial RZCY91AQGKW)
Android:    17 (SDK 37)
RAM:        not measured
Processor:  not measured (reported GPU: ARM Mali-G68, OpenGL ES 3.2)
Architecture: arm64-v8a (also supports armeabi-v7a, armeabi)
Display:    1080x2340, density 450 (override 454), refresh rate not measured
Audio:      AudioFlinger 48000 Hz, HAL frames 192/480/960
```

Tests performed on this device (v0.1.4 APK, 2026-11-27): cold launch probe 5,949.91 ms, 2/5 janky frames (40%), PSS 178,522 KB, no fatal tracebacks. `foreground_service_active` was **false** at probe time — native foreground-service runtime wiring is implemented in source but not proven active on-device.

**Device status at package finalisation:** the phone was reconnected. v0.1.9, v0.1.10 and v0.1.11 were installed and probed on SM-A176B (cold starts 447/337/332 ms respectively). The search pill fix was device-verified in v0.1.10. Library row taps still failed on v0.1.11; the final screen-level fallback in source (`c0a7034`) was deliberately not rebuilt into an APK at the review deadline. No Hindi-lyrics, scroll-precision or highlight-reset device capture was completed.

No emulator was used. No other physical devices were tested.
