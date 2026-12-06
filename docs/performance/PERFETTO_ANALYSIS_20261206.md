# Device Perfetto analysis — Melodify v0.1.20 (2026-12-06)

**Device:** RZCY91AQGKW (SM-A176B, Android 16 / SDK 37)
**APK:** v0.1.20 debug (`47642607425` release; trace-enabled rebuild `47647471849`/`47649959876`)
**Traces:** `melodify_0.1.20.perfetto-trace`, `melodify_startup_0.1.20.perfetto-trace`, `melodify_atrace_0.1.20.perfetto-trace`, `melodify_app_0.1.20.perfetto-trace`
**Processor:** `trace_processor_shell v59.1` (Perfetto)

## Method

```
adb shell perfetto -o /data/misc/perfetto-traces/<name> -t 13s -b 24mb \
    -a org.shivam.music.melodify sched freq gfx am wm dalvik
adb exec-out cat /data/misc/perfetto-traces/<name> > docs/performance/<name>
trace_processor_shell query <trace> "SELECT ..."
```

`/sdcard` is not writable by the Perfetto producer (errno 13); use
`/data/misc/perfetto-traces`. A background `adb shell "perfetto ... &"` is killed
when the shell exits — keep the `adb shell perfetto` process attached with
`subprocess.Popen` while interacting with the device.

## Results (app-inclusive trace)

| Metric | Value |
|---|---|
| Total slices | 33,630 |
| Display | 1080×2340 @ 60 Hz (`setDisplayModePtr`) |
| `NextFrameInterval 60_Hz` slices | present, 0.59–2.8 ms |
| `incrementJankyFrames` | 2 occurrences (0.03 / 0.01 ms) |
| App process slices | 6 dex extraction + SurfaceFlinger app-layer slices |
| App ATrace sections (`home_first_frame`, `screen_build:*`, `first_tap`) | **0 — not emitted** |

## Interpretation

- A real system trace was captured on hardware and parsed successfully; the
  device sustains a 60 Hz vsync cadence with only two janky-frame increments
  during a 13 s window that included a cold launch. That is consistent with the
  headless optimization results (`tab_switch_library` 25.53 ms, `tab_switch_home`
  9.9 ms post-OI-014/DEC-025).
- The custom `android.os.Trace` sections did **not** appear even with the
  `perfetto_enabled` marker present and `-a <pkg>` set. The marker/JNI path is
  therefore unverified on device; do not claim app-section timings. The
  in-process `PerfettoTraceService.records()` deque remains the fallback source
  for section durations, exportable via activity telemetry.
- A late attempt to diagnose this with a debug log line was blocked when the
  device screen locked; further device work needs the device unlocked.

## Verification tier

**Device (system trace) — PASS.** **Device (in-app sections) — NOT VERIFIED.**
OI-004 stays at Implemented + Headless/CI + partial Device; it is not promoted
to full Device-Verified.

Raw traces and screenshots are retained in this folder; do not delete them.
