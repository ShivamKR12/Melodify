# Melodify — Living Knowledge Base Index

> **Single canonical entrypoint for all AI agents (Antigravity & OpenCode).** Read this file + root `AGENTS.md` first. Do **not** create new ad-hoc `docs/planning/*_DATE.md` or standalone report files — update this Knowledge Base instead.

<!-- kb:auto:start -->
- **Canonical repo root:** `C:\Users\Shivam\Desktop\Melodify` (legacy `Desktop\Music` is frozen archive)
- **Git state:** branch `shivam/consolidated-device-pass` @ `2239112` · dirty entries: `54` · hooks: `.githooks`
- **Codebase footprint:** `63` Python modules · `21` KV screens · `8` shared skills · `33` test files
- **Rule/skill parity:** `1 warning(s)` (GEMINI.md does not reference canonical AGENTS.md (pending consolidation).)
- **Active peer claims:** opencode:32519cfe15 (10 scope(s)); antigravity:00a25b2769 (7 scope(s))
- **Latest peer handoff:** `921944f4ab53` from `antigravity` (shivam/consolidated-device-pass @ 2239112)
<!-- kb:auto:end -->

## 1. Where Everything Lives (Fast Agent Routing)

| File | Purpose | How It Updates |
|---|---|---|
| [`AGENTS.md`](../../AGENTS.md) | **Canonical rulebook** for both Antigravity & OpenCode (constraints, invariants §6–§25, 4-tier verification, change process, peer-sync) | Manual on rule changes; parity checked against `GEMINI.md` / `.agents/rules/` |
| [`.agents/skills/*`](../../.agents/skills/) | **Shared skills library** auto-discovered by both Antigravity and OpenCode (`kivy-music-player-engineering`, `kivy-ui-visual-audit`, `kivymd-mobile-design`, `mobile-accessibility`, `android-emulator-skill`, etc.) | Shared skills folder (no duplicate copies elsewhere) |
| [`.opencode/`](../../.opencode/) | OpenCode-only agents (`.opencode/agents/*`), slash commands (`/sync`, `/parallel`), permissions | OpenCode shims only |
| [`docs/kb/ARCHITECTURE.md`](ARCHITECTURE.md) | System structure, coordinator/service/DB/audio boundaries + live AST module/symbol/screen/test map | **Auto-updated** via `tools/kb_sync.py` (`.githooks/pre-commit` + `publish_handoff`) |
| [`docs/kb/DECISIONS.md`](DECISIONS.md) | Consolidated **Decision & Root-Cause Ledger** (`DEC-001+`): Why things are built/fixed this way, rejected alternatives, gotchas | Updated alongside design/bugfix changes (no disjoint report files!) |
| [`docs/kb/OPEN_ITEMS.md`](OPEN_ITEMS.md) | Single backlog & **4-Tier Verification Matrix** (Designed / Implemented / Headless / Device) | Updated as items advance through implementation & device checks |
| [`docs/kb/CHANGELOG.md`](CHANGELOG.md) & `changelog.jsonl` | Append-only chronological change log with `Why:` rationales, subsystems, and changed files | **Auto-appended** by `.githooks/commit-msg` + `tools/kb_sync.py` |
| [`docs/kb/ARCHIVE_INDEX.md`](ARCHIVE_INDEX.md) | SHA-256-verified map of all historical reports (`docs/archive/` + `brain/3fa220f8-*/`) so zero history or reasoning is lost | Immutable once archived; run `tools/kb_sync.py verify-archive` if needed |

---

## 2. Unified Rules & Workflow Protocol (For Every Agent & Session)

1. **Before touching code:**
   - Call `sync_status()` + `read_local_inbox()` to check active claims, dirty WIP, and messages from the peer agent.
   - Read this `INDEX.md`, check relevant sections in `DECISIONS.md` / `ARCHITECTURE.md` / `OPEN_ITEMS.md`, and read vendored `docs/api/*.md` for Kivy/KivyMD/yt-dlp work.
   - Claim files you will edit via `claim_workspace(task=..., files=[...])`.
2. **While implementing:**
   - Put active intent in `OPEN_ITEMS.md` (and/or a new `DEC-XXX` row in `DECISIONS.md` if adding architecture or fixing a non-obvious root cause) — **never** spawn another one-off `*_2026-XX-XX.md` report file.
   - Put a concise `Why: <root cause / design reason>` trailer in your commit message body so `.githooks/commit-msg` captures reasoning automatically into `changelog.jsonl`.
3. **Verification honesty (`GEMINI.md` §20 / `AGENTS.md`):**
   - Separate **Designed** vs **Implemented** vs **Verified** across **Unit**, **Integration/Headless**, **Device**, and **Telemetry** tiers.
   - Run affected unit tests first, then `python tests/run_all_tests.py` (noting any host proxy/SSL environment caveats explicitly).
4. **Before pausing, switching tools, or hitting quota:**
   - Call `publish_handoff(...)` — this automatically refreshes `docs/kb/` via `tools/kb_sync.py` and hands complete state to the peer agent.
