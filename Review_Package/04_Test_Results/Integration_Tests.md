# Integration test inventory — mocks vs real environment

Full raw output: `Test_Execution.txt` (25 suites, 25 passed, 233.15 s, 2026-11-30).

| Suite | Mocked / synthetic | Real environment | Notes |
|---|---|---|---|
| Lyrics Engine & Centering Math | LRC strings, headless widget state | No network | Pure math + scroll-state logic |
| Player Queue & Audio Precision | Muted audio, synthetic tracks | Real queue/DB logic | No audible output |
| Audio PCM DSP & Buffer State Machine | Local HTTP server for range/buffer tests | **Real** WAV/MP3/Opus/M4A decoding, real SDL2 device open/queue/close, real DSP CPU telemetry | Desktop-only; Android decoder unverified |
| Interactive Widgets Action Binding | Static KV/Python source scan | Real filesystem | Detects unbound buttons and missing app methods |
| Settings & SQLite Persistence | Headless app | **Real** SQLite file | Theme/toggle round-trip |
| SQLite Worker, WAL, FK & Unicode | Synthetic concurrent load | **Real** SQLite file | 120 writes + 160 reads, 0 errors |
| Android Media Lifecycle & MediaStore | **Mocked JNI**, mocked `ContentResolver` | Real snapshot serialization/DB | Explicitly not a physical-device proof |
| 5-Level Logging | Headless | Real Kivy log file | All five levels emitted |
| Artwork Cleanliness & Geometry | Headless rendering | Real widget tree | Bounding boxes, disabled hidden overlays |
| Artist & Album Dynamic Invariants | Headless | Real SQLite + live metadata fetch | Real tracks only |
| Podcasts & Trending | Headless | **Real** LRCLIB/YouTube/JioSaavn network | Live data |
| Backend & SQLite Integration | Muted engine, synthetic playlist names | **Real** SQLite + live search history | 21/21 checks |
| Historical Verification Battery | Headless rendering | Real audio file header parse, real lyrics network | Test 2 skipped in last run because the sample WAV was absent on disk |
| SimpMusic Features & Dynamic Playlists | Unit stubs | Real SQLite settings | AutoEq/SponsorBlock/Discord logic |
| Multi-Source Providers | None | **Real** JioSaavn/YouTube/Spotify network | Live extraction, import, arbitration |
| SimpMusic UI/UX Parity | Headless `NoTransition` override, synthetic sizes | Real widget tree | Fade/slide transition assignment verified statically |
| SimpMusic Dynamic Palette | Synthetic images | Real quantisation from image | Cached retrieval measured |
| Mini Player Startup & Swipe Dismiss | Synthetic touch objects | Real screen manager | Tap/swipe routing |
| YouTube Buffering | Local HTTP server + synthetic stream | Real `BufferManager` state machine | No real YouTube network here |
| YouTube Extraction Resilience | Mocked client tiers / PO-token hook | Real URL redaction, local HTTP 403→200 recovery | No real BotGuard challenge |
| Dynamic Recommendation Engine | Synthetic listener events | **Real** SQLite | 13/13 math and boundary tests |
| Performance Telemetry | Headless clock/memory stubs | Real AudioEngine PCM chunk | Telemetry counters only, not frame pacing |
| Modular App Coordinators | AST/static analysis + stub app | Real imports | Resolves 203 KV `app.<method>()` bindings |
| Comprehensive 13-Suite UI/UX Audit | Headless rendering/synthetic touches | Real DB-backed screens | 15/15 internal suites |
| UI Interaction Regressions | Static source checks + headless widgets | Real DB filter probes | Content filters, font asset, scroll effect, badges, tracker offset, feedback reset |

## What headless passes do NOT prove

- Real audio decoding on Android (`SoundAndroidPlayer`) or background playback.
- Native foreground-service runtime state, notification controls, audio-focus interruptions.
- GPU/VSync frame pacing, texture upload cost, and 60/120 Hz touch latency.
- Battery/energy consumption, long-session memory leaks.
- Real unstable-network recovery (packet loss, captive portals, HTTP 403 churn).
- Visual shape of the search pill and actual Hindi lyric glyph rendering.
