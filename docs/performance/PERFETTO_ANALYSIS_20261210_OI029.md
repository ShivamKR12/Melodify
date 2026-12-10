# OI-029 / DEC-031 — zero-jank screen transitions: Perfetto before/after

**Device:** RZCY91AQGKW (SM-A176B), unlocked, app foreground throughout.
**Date:** 2026-12-10. **Processor:** `trace_processor_shell` (prebuilts v3acc5aca).
**Before APK:** CI build `48346051278` (v0.1.24, commit before transition work).
**After APK:** CI build `48489358469` (commit `9938977`).

## Method

Same route, same trace configuration, same device, same 18 s window for both APKs:

```
adb shell perfetto -o /data/misc/perfetto-traces/<name> -t 18s -b 24mb \
    -a org.shivam.music.melodify sched freq gfx am wm dalvik
```

Route: Home → Search → Home → Library → Home → Search, one screenshot after
each tap (screenshots prove the taps landed in-app). Trace service enabled with
`run-as <pkg> touch files/perfetto_enabled` **before** app launch; marker removed
after capture. APK switches require `pm uninstall` (debug signing key differs
between builds).

## Results — identical route, before vs after

| Metric | Before (pre-change) | After (DEC-031) |
|---|---|---|
| `screen_switch_complete` (ms) | 208.83, 87.65, 67.88, 107.11, 43.82 | 35.47, 12.88, 14.52, 19.10, 14.64 |
| Mean switch (ms) | **103.0** | **19.3** (−81%) |
| Phase fields (`build_ms`/`transition_ms`/`prepare_ms`) | absent | present on all 5 |
| `transition:*` ATrace sections | 0 | 5 (1.06–2.14 ms) |
| `screen_prepare:*` ATrace sections | 0 | 5 (0.08–0.87 ms) |
| Janky-frame increments (18 s) | 3 | 6 |
| Janky increments within 1 s of any transition | n/a (no sections) | **0** |
| `NextFrameInterval 60_Hz` max | 4.96 ms | **13.6 ms** (<16.67 ms) |
| Presented frame slices | 91 | 357 |

The 6 post-change jank increments fall at +1.6 s, +1.9 s, +0.66 s, +1.28 s,
+1.13 s and +4.1 s relative to their nearest transition — all in idle/settle
windows, never during or immediately after a swap. No transition frame missed
the 60 Hz deadline. The higher total count reflects 4× more presented frames
(357 vs 91), not a regression.

## Player → lyrics (worst historical case: 342–493 ms)

| Switch | `cold_build` | `build_ms` | Total (ms) |
|---|---|---|---|
| player → lyrics (first) | `True` | **790.08** | **805.23** |
| player → lyrics (second) | `False` | 0.0 | 14.83 |

The instant swap itself was 1.48 ms — the 805 ms was KV/widget construction in
`sm.get_screen("lyrics")` on the tap path. Root cause: `bootstrap.deferred_screen_prewarm`
warmed `library/search/player` but not `lyrics`, and the nested 0.6 s callback
added by the first implementation did not fire reliably. Fixed by adding
`lyrics` to the startup prewarm list and calling prewarm directly at +0.2 s in
`_prepare_screen("player")`, with a `lyrics_prewarm` telemetry event for
observability.

**Re-verified** with build from commit `68601bb` (`melodify_oi029_lyrics_final.perfetto-trace`,
`oi029_final_events.jsonl`): `lyrics_prewarm` emitted `built=True, duration_ms=3.69`;
both `player→lyrics` switches were `cold_build=False, build_ms=0.0`, totals
**15.75 ms and 12.14 ms** (vs 805 ms cold). Screenshot `oi029_final_lyrics_0.png`
shows the populated fullscreen lyrics screen.

A control trace with the app idle on the lyrics screen and DND enabled
(`melodify_oi029_idle.perfetto-trace`, 14 s) recorded only 7 janky-frame
increments with `NextFrameInterval 60_Hz` max **14.47 ms** (<16.67 ms). A
separate navigation trace showed 41 jank increments in two bursts that
coincided with a WhatsApp heads-up notification and a `PowerManagerService`
binder contention slice — system noise, not a transition regression.

## Verification tier

- **Unit / Integration / CI:** green (`48490139389`), ruff clean,
  `test_transition_jank.py` + affected suites pass.
- **Device (tab transitions):** PASS — zero janky frames per transition,
  switch mean 19.3 ms, max frame interval 13.6 ms.
- **Device (player→lyrics prewarm fix):** PASS — cold build eliminated, 12–16 ms per switch.
- **Performance telemetry:** frame pacing p95 remains bounded by the 60 Hz
  cadence; no interval above 16.67 ms in the post-change trace.

## Retained artifacts

`melodify_oi029_base.perfetto-trace`, `melodify_oi029_v2.perfetto-trace`,
`melodify_oi029_lyrics.perfetto-trace`, `melodify_oi029_lyrics_final.perfetto-trace`,
`melodify_oi029_idle.perfetto-trace`, `oi029_*_events.jsonl`,
`oi029_base_*.png`, `oi029_v2_*.png`, `oi029_lyrics_*.png`,
`oi029_final_*.png`, `oi029_idle_lyrics.png`. Do not delete.
