# Perfetto capture (DEC-026 part 4)

Trace sections are emitted **only** when Melodify runs on Android with:

```bash
adb shell setprop log.tag.Melodify DEBUG   # optional, raises log verbosity
# Enable tracing for the app process via the env var passed at launch:
adb shell "MELODIFY_PERFETTO=1 am start -n org.shivam.music.melodify/org.kivy.android.PythonActivity"
```

With a **debug APK** the toggle can be set at runtime without rebuilding:

```bash
adb shell run-as org.shivam.music.melodify touch files/perfetto_enabled
# ...capture, then disable again:
adb shell run-as org.shivam.music.melodify rm files/perfetto_enabled
```

An env var baked into `buildozer.spec` also works but must never ship in a
release build; production startup performs only a boolean/marker check and
emits no sections when the marker is absent.

## Capture

```bash
adb shell perfetto -o /sdcard/melodify.perfetto-trace -t 12s -b 16mb \
    sched freq gfx am wm
adb pull /sdcard/melodify.perfetto-trace docs/performance/
```

Start the capture immediately before tapping a screen, then open the trace at
<https://ui.perfetto.dev>. Relevant sections emitted by the app:

| Section | Where | Meaning |
|---|---|---|
| `home_first_frame` | `app_core/bootstrap.py::stage_1_populate_home` | Home snapshot applied on the UI thread |
| `screen_build:<name>` | `app_core/navigation_coordinator.py::switch_screen` | Lazy screen construction (first visit) |
| `first_tap` | `views/screens.py::_screen_touch_down` | First user tap after startup |

The in-process `services/perfetto_trace.get_trace_service().records()` deque also
holds bounded `(section, duration_ms)` entries that can be exported through the
existing activity telemetry if a full host trace is unavailable.

## Analysis checklist

- `home_first_frame` should fit inside one frame budget (<16 ms at 60 Hz); a long
  slice means DB/UI work still runs synchronously on startup.
- `screen_build:*` should appear only on first visit; a repeat means the lazy
  cache is not being used.
- `first_tap` → next frame should be <200 ms on-device; longer means touch
  arbitration or layout work is blocking the main thread.

Keep every capture as raw JSON/screenshot evidence under `docs/performance/`.
