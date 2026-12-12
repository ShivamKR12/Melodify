# AGENTS.md — Global Software Factory Rules & Guardrails (OpenCode)

Mirrored from repo-root `AGENTS.md` for OpenCode compatibility.
The 12 Software Factory Rules (Anti-Slop Engineering) are embedded directly into
global guardrails, sub-agent definitions, and lifecycle hooks.

---

## Project Overview

**Melodify** — Kivy/KivyMD 2.0 mobile music app (YouTube/Spotify/JioSaavn streaming + local library).
- Target: Android (API 21–33) + Desktop preview (360×640 reference viewport)
- Architecture: MVC with single-responsibility coordinators under `app_core/`
- Audio: `audio_engine.py` → `decoder_manager.py` → `dsp_pipeline.py` → `audio_output.py` (desktop); `AndroidAudioEffectBridge` (Android)
- Database: SQLite WAL + single-writer `DatabaseWorker` (daemon thread)
- UI: `views/main.kv` includes 21 screen KV files; `LazyScreenManager` for on-demand loading

---

## 12 Software Factory Rules (Embedded)

### Rule 1 — Maintain the Factory Loop
**Balance forward velocity with strict verification ("back pressure"). Never skip validation steps.**

### Rule 2 — Preserve Architectural Integrity
**Actively prevent codebase degradation over long horizons.**

### Rule 3 — Plan Before Building (Expected Pain)
**Invest upfront planning strictly on high-pain decisions (schemas, interfaces, data flow). Skip over-planning minor details.**

### Rule 4 — Align Visually
**Output ASCII diagrams, flowcharts, or structural previews before implementation starts.**

### Rule 5 — Verify via Deterministic Tests
**Run or write concrete unit/integration tests for every change; never assume code works.**

### Rule 6 — Respect & Enforce Linting
**Run project linters/type-checkers. Never bypass rules; propose new lint rules for recurring AI mistakes.**

### Rule 7 — Use Feature Flags
**Wrap risky/incomplete features behind flags to decouple deployment from release.**

### Rule 8 — Keep Context Unified
**Link plans, diffs, test outputs, and rationale in one clear thread/PR.**

### Rule 9 — Optimize Verification Order
**Fast, cheap checks first (lint/typecheck/targeted unit tests) before heavy integration suites.**

### Rule 10 — Control Context Hygiene
**Keep context focused on relevant files and clean specifications.**

### Rule 11 — Prioritize Outcomes Over Output
**Minimal, high-signal diffs. Never submit unverified code.**

### Rule 12 — Prepare for Human Review
**Small, self-contained PRs with clear What/Why/How/Risks/Verification.**

### Rule 13 — Ponytail Ladder (Minimalism & Reusability)
**Before writing code, stop at the first rung that holds:**
1. Does it need to exist? → 2. Already in the codebase? → 3. Standard library?
→ 4. Native platform feature? → 5. Installed dependency? → 6. Can it be one line?
→ 7. Only then the minimum that works + one small test if it has logic.

**Lazy, not negligent:** never cut validation, error handling, security, or accessibility.
Risky logic (branch, loop, parser, money, security) ships with one small test.

---

## Global Rules (Non-Negotiable)

### 1. Architecture & Code Organization
- **Never grow `main.py`** — it's a ~500-line delegating shell only
- Business logic lives in `app_core/` coordinators
- Services under `services/` — single responsibility, no circular deps
- Models under `models/` — `TrackModel.from_dict()`/`to_dict()` for thread/DB serialization
- Views under `views/` — screens in `screens.py`, components in `components.py`, KV in `views/screens/`

### 2. Threading & UI Invariants
- **Never block the Kivy UI thread** — all I/O, DB, network off main thread
- Marshal UI updates via `Clock.schedule_once`
- Hidden overlays must be `disabled: True`, not just transparent
- Explicit bar heights (`dp(80)`/`dp(72)`), no `minimum_height` for stacked layouts

### 3. Audio & DSP
- `dsp_pipeline.py` must NOT import `scipy.signal` at module load — lazy import only
- Progressive caching via `buffer_manager.py`; hardened extraction via `youtube_extractor.py`

### 4. Database
- SQLite WAL + `PRAGMA foreign_keys=ON`, `synchronous=NORMAL`, `busy_timeout=5000`
- Single-writer `DatabaseWorker` (daemon thread) for all writes
- Guard all numeric casts (`TrackModel.from_dict`, `is_podcast_item`) with `_safe_int`

### 5. Theming & Fonts
- Dynamic palette from artwork — **debounce** per `GEMINI.md` §10
- Bundled `fonts/NotoSansDevanagari.ttf` (OFL) registered as `AppUnicodeFont` for lyrics/titles
- Global UI font stays Roboto

### 6. Verification Standards (4-Tier)
| Tier | Scope | When |
|------|-------|------|
| **Unit** | Single module, mocked deps | Every change |
| **Integration/Headless** | Multi-module, `KIVY_HEADLESS=1` | Pre-push |
| **Device** | Real Android, adb screenshots/logcat | UI, audio, DSP, lifecycle changes |
| **Performance** | Startup latency, frame pacing, memory | Benchmarks + CI |

**Never treat headless passes as proof of real audio/DSP/Android lifecycle.**

### 7. Change Process (Mandatory)
1. Research → 2. Plan → 3. Code → 4. Unit Tests → 5. Deploy → 6. Physical Test (optional) → 7. Repeat

---

## Coding Style

### Python
- Type hints on all public functions/classes
- `ruff` for lint/format (line length 100, target `py313`)
- No `# type: ignore` without justification comment
- Lazy imports for heavy deps (`scipy`, `yt-dlp`, `android`)

### Kivy/KV
- KivyMD 2.0 API: `MDButton`/`MDButtonText`, `style="text"`
- `#:include` screen KV files from `views/screens/`
- `LazyScreenManager` instantiates screens on first visit
- Explicit `size_hint_y: None` + `height:` for conditional visibility (not `adaptive_height`)

### Git/Commits
- Conventional Commits: `feat(scope):`, `fix(scope):`, `refactor(scope):`, `test(scope):`
- **Always include `Why:` trailer**
- Squash fixup commits before push

---

*This file mirrors repo-root `AGENTS.md`. Keep both in sync.*
*Last updated: 2026-12-11*
