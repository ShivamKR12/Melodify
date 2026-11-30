# Known problems, behaviour and engineering decisions

Everything below is honest about what is unresolved. "Investigation" uses: Not started / In progress / Improved / Resolved.

## Confirmed and suspected problems

| Problem | Current behaviour | Suspected cause | Investigation |
|---|---|---|---|
| v0.1.9 not device-tested | APK built and downloaded; phone disconnected at handoff | External connection, not code | Not started — reconnect phone and probe |
| Foreground media service not proven active | `dumpsys` reported `foreground_service_active: false` in the last probe | Native service wiring exists in source but runtime start/bind path not exercised | In progress |
| Search pill state-layer shape | Pink/purple fill had square bottom corners in v0.1.9 | KivyMD filled `MDTextField` ignored custom fill colours while `theme_bg_color == "Primary"` and always used `radius[0], radius[1], 0, 0` | **Resolved on device (v0.1.10)** by `theme_bg_color: "Custom"`; screenshot `v0110_search.png` |
| Library rows / collection cards on device | Chips and FAB work; Favorites/Artists/Most Played/Downloaded cards and song rows did not respond on v0.1.11 (device sweep screenshots `probe_*`) | Parent `MDScrollView` consumes the gesture before child widgets receive `on_touch_up` | Improved — generic screen-level tap fallback applied to 11 screens in v0.1.15; **device verification pending** |
| Back navigation from library sub-screens | Could not be validated because sub-screens did not open from cards | Same card tap failure | Pending re-test after v0.1.15 |
| UP NEXT sheet close X / hardware Back | Neither dismissed the sheet on v0.1.11; swipe-down from the drag handle did | Drag-handle button/back dispatch path may be blocked by sheet grab/state check | **Open confirmed defect** — no fix committed; swipe-down is the only working dismissal |
| Library cards/rows/back navigation after generic tap fallback | Generic screen-level fallback shipped in v0.1.15 | Parent ScrollView consumed touches | **Open verification gap** — v0.1.15 APK downloaded but never installed (device disconnected); headless only |
| Android progressive playback | Android still downloads whole file before playback | No native streaming source integrated | **Open (Phase 1 review item)** — documented trade-off; not fixed |
| Startup DB reads on UI thread | Warmup stages execute synchronous DB reads on main thread | DB worker only owns writes | **Open (Phase 2 review item)** — not fixed |
| Duplicate desktop stream transfer | FFmpeg + BufferManager fetch same URL | Separate playback/cache paths | **Open (Phase 2 review item)** — not fixed |
| Decoder stall telemetry | Stall counter not fed from real decoder starvation | Missing instrumentation | **Open (Phase 2 review item)** — not fixed |
| Target API 33 vs Play API 36 | `android.api = 33` | Play requirement from Aug 2026 | **Open (Phase 3 review item)** — not changed |
| Global Animation monkey patch | Still global in `main.py` with swallowed exceptions | Historical Python 3.12 workaround | **Open (Phase 2 review item)** — not isolated |
| Device memory after heavy UI | PSS 620 MB after playback + lyrics + queue sheet (earlier baseline 178 MB) | Likely artwork/texture/cache growth; no long-session profile yet | Not resolved — captured in `05_Performance/device_meminfo_v0111.txt` |
| Search hint label overlaps typed text | While typing, hint "Search for songs..." renders above the typed value instead of disappearing | KivyMD `MDTextField` hint animation with custom height/padding | Low priority, device-observed in `final_v0111_search_typing.png` |
| Scroll feel on device | No-inertia effect installed; device confirmation pending | KivyMD `StretchOverScrollStencil` friction 0.015 caused long fling/stretch | Improved — `PreciseScrollEffect`; device re-test pending |
| Hindi lyrics tofu / drift | Bundled font + tracker offset fixed in source; device confirmation pending | Global Roboto lacked Devanagari; tracker ignored `lyrics_timing_offset` | Improved — cmap verified + offset unit check; device visual pending |
| Occasional buffering stall on unstable network | Not reproducible in headless local-HTTP tests | Decoder/network interaction under real packet loss | Not started — scenario 1 test needed |
| Extraction HTTP 403 | Handled by tiered retry + stream refresh in code; live reliability varies by provider/PO-token | YouTube BotGuard / token requirements | In progress |
| Frame pacing stutter | Desktop telemetry p50 29.46 ms, 71.43% misses >16.67 ms; device 2/5 janky frames | Mixed causes: texture upload, palette extraction, software rendering on desktop | Improved — lazy SciPy + async artwork; Perfetto trace needed |
| Long-session memory | Desktop peak RSS 1,132 MiB after 23 samples | Artwork/cache growth, Kivy textures, possible leaks | Not started |
| Battery during extended playback | Not measured | — | Not started |
| Build reproducibility | CI installs unpinned `buildozer`/`cython<3.0`; NDK version not recorded | Workflow uses loose versions while app spec pins runtime libs | In progress |
| Root `requirements.txt` vs Android pins | Root uses `>=` specifiers; `buildozer.spec` pins exact versions | Historical convenience | Known technical debt, intentionally not changed in this pass |

## Deliberate trade-offs (not accidental debt)

1. **File-based buffering instead of an in-memory ring buffer.** Simpler memory management on low-end devices and atomic completion semantics. The performance difference has not been measured.
2. **Lazy SciPy + NumPy fallback.** Saves ~2.5 s cold start. Before the 2 s warm-up completes, EQ processing uses the slower pure-NumPy cascade; this was measured only in headless CPU telemetry, not on Android.
3. **Spotify is metadata/import only.** Avoids licensing/streaming claims; actual audio resolves through JioSaavn or YouTube. The misleading search chip was removed rather than faking results.
4. **Bundled OFL font used only for mixed-script labels.** The global KivyMD font stays Roboto so icon/navigation glyphs remain stable; Pango font fallback is unavailable with the sdl2 text provider.
5. **KivyMD state-layer reset on every touch end.** Prioritises touch correctness over desktop hover styling; desktop hover is not a target platform.
6. **Coordinator decomposition instead of further monolith growth.** `main.py` is intentionally a thin shell; new behaviour goes into `app_core/` coordinators.
7. **Explicit `NoTransition()` branches under `KIVY_HEADLESS=1`.** Tests rely on these paths; they are deliberately preserved.

## Regression history worth reviewing

- Classic/desktop UI mode was implemented then removed (`5e50e8c`, `7456773`) — residual docs/screenshots referencing dual mode are obsolete.
- Font resolution flipped to Roboto globally in v0.1.8 to cure English tofu, reintroducing Hindi tofu; v0.1.9 uses a bundled dual-coverage face for lyrics only.
- `EmbeddedRecycleView` manual touch re-dispatch (v0.1.6) fixed a crash but broke row clicks and left highlights stuck; v0.1.9 restores standard Kivy dispatch.
- Lazy SciPy import produced a false DSP CPU regression in the telemetry suite; fixed by warming the vectorized backend in that test.
