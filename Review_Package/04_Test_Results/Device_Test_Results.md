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
| v0.1.11 | Installed (`versionName=0.1.11`, `TotalTime: 332 ms`); row taps **still failed** in device tap test. A screen-level tap fallback was implemented afterwards in `c0a7034` but deliberately **not rebuilt/device-tested** (review handoff deadline) |

The v0.1.5 install required a full uninstall: `INSTALL_FAILED_UPDATE_INCOMPATIBLE` occurred because the Buildozer debug signing key changed when `buildozer.spec` changed. A first attempt with `pm uninstall -k` left a stale package entry; `pm uninstall` (full) resolved it.

## Failures encountered and recovery

| Failure | Cause | Recovery / status |
|---|---|---|
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` on v0.1.5 | Different debug signing key vs installed v0.1.4 | Full `pm uninstall`, then install succeeded |
| `INSTALL_FAILED_VERIFICATION_FAILURE` after `-k` uninstall | Stale package metadata/data owned by previous signature | Disable package verifier settings for `adb`, full uninstall, then install |
| `adb: device not found` (repeated) | USB connection dropped/unauthorised | Reconnect requested; unresolved at handoff |
| PowerShell `adb exec-out screencap -p > file` produced corrupt PNG | PowerShell text redirection rewrote binary bytes | Switched to `adb shell screencap -p /sdcard/...` + `adb pull` |
| Headless `Window.screenshot()` produced a black frame | No real GL surface in headless mode | Device screenshot required instead |

## Outstanding device verification checklist for v0.1.9

1. DONE — installed v0.1.9/10/11, `versionName` correct.
2. DONE — search pill verified uniform in v0.1.10 (`v0110_search.png`).
3. PARTIAL — chips verified; row taps still failed through v0.1.11; final fallback in `c0a7034` needs an APK.
4. NOT DONE — precise-scroll feel capture.
5. NOT DONE — settings highlight-off test.
6. NOT DONE — Hindi lyrics glyph/sync check on a real device.
7. PARTIAL — logcat captured (`android_v0111_logcat.txt`); launch time recorded; fresh jank/PSS probe not re-run.
8. NOT DONE — Perfetto trace.
