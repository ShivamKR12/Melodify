# Device test results — SM-A176B (Samsung Galaxy A17)

## Device

```
Serial:        RZCY91AQGKW
Android:       17 (SDK 37)
ABI:           arm64-v8a, armeabi-v7a, armeabi
Display:       1080x2340, density 450 (override 454)
GPU:           ARM Mali-G68, OpenGL ES 3.2
Audio:         AudioFlinger 48000 Hz, HAL frames 192/480/960
Local music:   2 files on sdcard
```

## Last completed device probe (v0.1.4 APK, 2026-11-27)

Source: `KivyMusicApp/docs/performance/android_device_probe.json` (included source copy).

| Metric | Value |
|---|---|
| Launch probe window | 5,949.91 ms |
| Graphics frames | 5 total, 2 janky (40.00%) |
| Total PSS | 178,522 KB |
| `foreground_service_active` | false |
| Fatal Python/Java tracebacks | none |
| Engine priority | `SoundAndroidPlayer` registered ahead of SDL2 |
| Text provider | sdl2 |

This probe proves startup/no-crash behaviour for **v0.1.4 only**. It does not prove foreground service activation or media-button control on-device.

## APK status at package creation

| Build | Status |
|---|---|
| v0.1.3 | Released on GitHub; local `kivymusicapp-0.1.3-arm64-v8a-debug.apk` present |
| v0.1.4 | Installed on device 2026-11-27 12:55; last device-tested build |
| v0.1.5 | Built by CI, downloaded, installed after uninstalling v0.1.4; cold `am start -W` `TotalTime: 407 ms` |
| v0.1.9 | Installed on device after full uninstall; `versionName=0.1.9`; cold `am start -W TotalTime: 447 ms`. Search pill defect confirmed by screenshot; chips worked; row taps still failed |
| v0.1.10 | Installed (`versionName=0.1.10`, `TotalTime: 337 ms`); **search pill fixed** — uniform grey pill, no square-corner pink fill. Row taps still failed |
| v0.1.11 | Installed (`versionName=0.1.11`, `TotalTime: 332 ms`); historical row-tap issue fixed afterwards in `v0.1.18`+ |
| v0.1.18 (`df22000`) | **Device-Verified ✅** — `dispatch_recycled_row_tap` fixed, hidden overlay touch blockers removed, Home/Library/Nav taps all responsive (`06_Runtime_Evidence/Screenshots/v019_*` & `v0.1.18_final`) |
| v0.1.19 / v0.1.20 (`432ba0c`–`b0cebb0`) | **Device-Verified ✅** — `OI-020` Search filter dialog / focus history / Library Spotify import, cross-OS DB isolation, Perfetto `home_first_frame=22.758ms` & `first_tap=6.392ms` (`05_Performance/PERFETTO_ANALYSIS_20261206.md`) |
| v0.1.21 / v0.1.22 (`40d72be`) | **Device-Verified ✅** — `OI-021` clean Android Offline Songs (`2` valid tracks, `0` excluded hits), `OI-002` two-pass MiniPlayer swipe dismiss, `KivyMusicSession` + `MediaStyle` 5-action notification + `AndroidAudioFX` 5 bands (`Device_Pass_v0122_summary.json`, `v0122_01`–`v0122_07`) |
| v0.1.23 (`0774892` -> `4553829`) | **Device-Verified ✅** — `OI-022` / `DEC-028`: opaque top-pinned 4×2 Home skeleton (`00_warm_06.png` → `02_home_warm_settled.png`), real YouTube artists & aligned thumbnails (`41_yt_kesariya_search.png`), `MDIcon` `music-note` instrumental markers, Devanagari lyrics, and immediate seek sync (`37_current_before_seek.png` `01:52` → `38_lyrics_seeked_mid_playing.png` `02:36`), `FINAL_LOGCAT_ERRORS=0` (`06_Runtime_Evidence/device_pass_20261207_oi022_final/`) |

The v0.1.5 install required a full uninstall: `INSTALL_FAILED_UPDATE_INCOMPATIBLE` occurred because the Buildozer debug signing key changed when `buildozer.spec` changed. A first attempt with `pm uninstall -k` left a stale package entry; `pm uninstall` (full) resolved it.

## Failures encountered and recovery

| Failure | Cause | Recovery / status |
|---|---|---|
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` on v0.1.5 | Different debug signing key vs installed v0.1.4 | Full `pm uninstall`, then install succeeded |
| `INSTALL_FAILED_VERIFICATION_FAILURE` after `-k` uninstall | Stale package metadata/data owned by previous signature | Disable package verifier settings for `adb`, full uninstall, then install |
| `adb: device not found` (repeated) | USB connection dropped/unauthorised | Reconnect requested; unresolved at handoff |
| PowerShell `adb exec-out screencap -p > file` produced corrupt PNG | PowerShell text redirection rewrote binary bytes | Switched to `adb shell screencap -p /sdcard/...` + `adb pull` |
| Headless `Window.screenshot()` produced a black frame | No real GL surface in headless mode | Device screenshot required instead |

## Consolidated verification summary (`v0.1.23`, 2026-12-07)

1. **DONE (`v0.1.18`+)** — Library/Home row taps, back navigation, Search pill, PreciseScrollEffect, hidden overlay collapse (`disabled: True`).
2. **DONE (`v0.1.20`)** — Perfetto trace (`22.758 ms` first frame, `6.392 ms` first tap, 60 Hz cadence) and `OI-020` Search Filters / focus history / cross-OS DB guard.
3. **DONE (`v0.1.22`)** — Clean Android `Offline Songs` (`OI-021`), swipe-down MiniPlayer dismiss (`OI-002`), live `YouTubeLoadingCircle`, `KivyMusicSession` + `MediaStyle` + `AndroidAudioFX`.
4. **DONE (`v0.1.23`)** — YouTube artist resolution (`Sony Music India`, `7clouds`), `TrackListItem` thumbnail layout sync, Devanagari lyrics + `MDIcon` `music-note` breaks, immediate seek sync (`01:52` → `02:36`), opaque top-pinned Frame-1 Home silhouette, and `FINAL_LOGCAT_ERRORS=0`.
