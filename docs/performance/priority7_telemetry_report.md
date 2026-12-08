# Priority 7 Device & Performance Telemetry Report

Generated UTC: `2026-12-08T19:32:50Z`

## Tier 4 — Live Windows Desktop Runtime Telemetry (Real SDL2/OpenGL + SDL2 Audio)

| Metric | Measured Value | Notes |
|---|---|---|
| Cold Startup (`app_usable`) | `3908.25` ms | `stages_ms={'build_done': 3613.88, 'on_start': 3616.39, 'splash_ready': 3908.25, 'app_usable': 3908.25}` |
| Time to First Audio (TTFA) | avg `84.943` ms (`n=1`) | DecoderManager + DSPPipeline + SDL2PCMOutput |
| UI Frame Pacing (p50 / p95 / p99 / max) | `65.235 / 2456.602 / 3112.757 / 3317.514` ms | `56` frames, avg `2.31` FPS, missed >16.67ms: `55` (`98.21%`), >33.3ms: `55` |
| Process RAM RSS (baseline / peak / current / delta) | `139.23 / 1043.13 / 1043.13 / 903.9` MiB | `24` RSS samples |
| DSP CPU Load (real-time budget) | `2.929%` | `0.0937s` DSP for `3.2s` audio (10-band RBJ EQ + Reverb), chunk p95=`12.634` ms |
| Buffer Stalls / Safety | `0` stalls (`0.0s`) | Live audio test played local WAV; remote buffer samples=`0` |
| Network Throughput / Retries | `0` bytes, `0` retries | Stream refreshes=`0` |

### Provider Live Probe Results

- `jiosaavn_search`: ok=`True`, latency=`418.83` ms, result=`10`, err=`None`
- `youtube_search`: ok=`True`, latency=`1376.73` ms, result=`3`, err=`None`
- `youtube_stream_extract`: ok=`True`, latency=`4873.74` ms, result=`mp4`, err=`None`

## Tier 3 — Android Physical Hardware Probe (`adb`)

- Status: **BLOCKED_APK_NOT_INSTALLED**
- Device: `samsung` `SM-A176B` (`RZCY91AQGKW`), Android SDK `37`, ABIs `arm64-v8a,armeabi-v7a,armeabi`
- APK Installed (`org.shivam.music.melodify`): `False`
- Blockers: `["Package 'org.shivam.music.melodify' is not installed on SM-A176B (RZCY91AQGKW).", 'Windows host cannot run `buildozer android debug` (WSL distro not installed).']`
