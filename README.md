# Melodify

A mobile-first music player built with **Kivy / KivyMD 2.0**: YouTube, Spotify
(metadata/import), JioSaavn and a local/offline library in one app. Reference
viewport is 360×640; Android layouts are constraint-based and scrollable.

Current version: **0.1.24** (`buildozer.spec`). Package: `org.shivam.music.melodify`.

## Features

- Multi-source search with a unified filter dialog (source + AI-content switch)
- Full-screen synchronized lyrics with mixed-script rendering (bundled
  Latin + Devanagari font, per-script fallbacks for other languages)
- Playback queue / Up Next (RecycleView), shuffle, repeat, favorite, seek
- Desktop PCM audio pipeline: decode → DSP (10-band EQ, reverb, limiter,
  crossfade) → output; Android uses `AndroidAudioEffectBridge`
- Progressive buffering, resilient YouTube extraction with tier fallback and
  PO-token hooks, cache eviction (LRU) and keyset-paginated library
- Unified startup: branded presplash → Home shimmer, lazy screen loading
- Foreground `MusicPlayback` service with MediaSession/MediaStyle notification
- Structured telemetry: `user_action`, `app_action`, domain events, metrics and
  traces, with secret redaction (opt-in HTTP sharing on Android)
- Debug-gated Perfetto trace sections (`MELODIFY_PERFETTO=1` or the on-device
  `files/perfetto_enabled` marker on a debug build)

## Quick start (desktop)

```bash
pip install -r requirements.txt   # Python 3.13 on the dev host
python main.py                     # run from the repository root
```

`ffmpeg` must be on PATH for desktop audio handling.

## Tests and CI

Large suites run **only on GitHub Actions** (`ubuntu-22.04`); the local Windows
host is too slow for them:

- `.github/workflows/test.yml` — ruff, KB parity, parallel unit/integration and
  Hypothesis suites, in-process `pytest`, 24-mutant suite, interaction benchmark
- `.github/workflows/mutation.yml` — unbounded full-app `mutmut` audit
- `.github/workflows/build.yml` — Buildozer debug APK + tagged GitHub Release

Locally, run only `ruff check` plus the single affected test file:

```bash
python -m ruff check <changed-files>
python tests/test_<affected>.py
```

Then push with `git -c http.sslBackend=openssl push origin main`.

After cloning on a new machine, enable the local hooks once:

```bash
git config core.hooksPath .githooks
```

The shared agent skills and rules in `.agents/skills/`, `.agents/rules/` and
`.agents/agents/` are tracked — a fresh clone gets them automatically. Raw
`docs/device_pass/` captures and Perfetto binaries are local-only; curated
copies live in the tracked `Review_Package/` folder.

## Android build

Buildozer requires Linux/WSL:

```bash
buildozer android debug
```

Debug signing changes when `buildozer.spec` changes — reinstall with a full
`adb uninstall org.shivam.music.melodify` (not `-k`). All ongoing work happens
directly on `main`; topic branches are merged and deleted.

## Project layout

| Path | Purpose |
|---|---|
| `main.py` | Thin delegating shell (`MusicApp`), no business logic |
| `app_core/` | Coordinators: bootstrap, state, services, navigation, playback UI, catalog, search, settings, lyrics |
| `controllers/` | `PlayerController`: playback state, queue, favorites |
| `services/` | Audio engine, DSP, buffering, extraction, providers, telemetry, platform bridges |
| `models/` | SQLite WAL worker, track model |
| `views/` | KV screens and shared widgets |
| `utils/` | Theming, media helpers, filters, haptics |
| `docs/kb/` | Living knowledge base: architecture, decisions, open items, changelog — **start at `INDEX.md`** |
| `docs/performance/` | Benchmarks, Perfetto captures and analysis (historical records kept) |
| `docs/device_pass/` | Physical-device evidence (real binary PNGs + telemetry) |
| `Review_Package/` | Curated review bundle; archived alongside versioned ZIPs |
| `tools/` | Device pass, KB sync, peer bridge, watchdog |

## Verification board

Four tiers are tracked in `docs/kb/OPEN_ITEMS.md`: **Designed → Implemented →
Headless-Verified → Device-Verified**. Headless passes never prove real audio,
glyph rendering, touch or frame pacing; those require the physical-device pass.

## Contributing

1. Read `AGENTS.md` (canonical rules) and `docs/kb/INDEX.md`.
2. Record scope/rationale in `docs/kb/OPEN_ITEMS.md` / `DECISIONS.md` before code.
3. Implement in small increments; include a `Why:` trailer in commits.
4. Verify locally (ruff + targeted test), then push to `main` for CI.
5. Batch device checks into one consolidated pass when hardware is attached.

## License

[MIT](LICENSE). Bundled `fonts/NotoSansDevanagari.ttf` remains under the SIL
Open Font License (`fonts/OFL.txt`).
