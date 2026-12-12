# Agent Capability Registry

The single catalog of **every skill, agent, command, plugin, MCP/Code Mode tool and helper
script** available in this repository, with *when to use it* and *how to prove it works*.
Agents must read this once per session instead of discovering the surface by trial and error.

- **Verified automatically:** `python tools/check_capabilities.py` (exit 1 on drift or malformed
  frontmatter). Runs in CI (`.github/workflows/test.yml`), so the registry cannot silently rot.
- **Rule/skill parity:** `python tools/kb_sync.py check-rules`.
- **Surface changes** (add/remove/rename a skill, agent, command, plugin or tool): update the
  matching table below in the same commit, or `check_capabilities.py` fails.

---

## 1. Skills (auto-discovered by both Antigravity and OpenCode)

Skills live in `.agents/skills/*/SKILL.md` (shared) and `.opencode/skills/*/SKILL.md`
(OpenCode-only). The skill tool loads them by id. Never hand-discover: pick from this table.

| Skill | Use when | How to invoke | Verify |
|---|---|---|---|
| `melodify-engineering-playbook` | **Always, proactively.** Standing lessons, debugging runbooks, performance rules, parallel/fuzz/mutation workflows, Android device evidence. | `skill("melodify-engineering-playbook")` | SKILL.md exists (auto-checked) |
| `kivy-music-player-engineering` | Building/diagnosing audio playback, synced lyrics, gesture arbitration, touch routing, YouTube ingestion, M3 theming, SQLite persistence, headless tests. | `skill("kivy-music-player-engineering")` | auto-checked |
| `kivy-ui-visual-audit` | Any UI layout change/review: overlaps, touch-stealing, nested scrolling, centering, `dp(80)`/`dp(72)` bars, hidden-overlay `disabled`, 4-tier audit. | `skill("kivy-ui-visual-audit")` | auto-checked |
| `kivymd-mobile-design` | Designing/styling KivyMD components; Material Design 3 guidelines. | `skill("kivymd-mobile-design")` | auto-checked |
| `mobile-accessibility` | Touch target sizing, contrast, keyboard navigation, descriptive actions. | `skill("mobile-accessibility")` | auto-checked |
| `android-emulator-skill` | Emulator lifecycle, semantic UI navigation, build automation, log monitoring. | `skill("android-emulator-skill")` | auto-checked |
| `be-delusional` | Turning a tame improvement request into a 10×–100× verifiable target. Mandatory rules: prove any ceiling claim, never touch tests, time everything. | `skill("be-delusional")` | auto-checked |
| `find-skills` | User wants a capability that may exist as an installable skill. | `skill("find-skills")` | auto-checked |
| `marketing-ideas` | Marketing/growth ideas for a SaaS or software product. | `skill("marketing-ideas")` | auto-checked |
| `ui-ux-pro-max` | UI/UX design intelligence: styles, palettes, font pairings, charts, stack guidance. | `skill("ui-ux-pro-max")` | auto-checked |
| `stale_session_microskills` | Bootstrapping learned repo facts from past TokenEconomizer/Antigravity sessions (local-only, gitignored). | `skill("stale_session_microskills")` | auto-checked (when present) |
| `graphify` | **Before any codebase question: the graph now exists** (`graphify-out/graph.json`, built 2026-12-12: 9,873 nodes, 19,470 edges, 597 communities). Structural lookups (`def`, `callers`, `callees`, `chain`, `importers`, `tests`, `outline`), broad `query`, `path`, `explain`, `section`; `graphify update .` after code changes (AST-only). | `skill("graphify")` or `/graphify` | `graphify def MusicApp` returns `main.py:140`; see AGENTS.md §graphify |
| `opencode` (built-in) | Any question about OpenCode itself: config, plugins, SDK, server/API, agents, commands, skills, tools, MCP. | `skill("opencode")` | built-in |
| `report` (built-in) | User wants to report an OpenCode issue/bug; collects diagnostics and publishes via `gh`. | `skill("report")` | built-in |

---

## 2. Agents (OpenCode subagents)

Definitions in `.opencode/agents/*.md`. Invoke via the `subagent` tool with the exact `agent` id.
Every subagent prompt that explores code **must include** the graphify rule
(use `graphify-out/graph.json` before grep/read when it exists).

| Agent | Role | Invoke | Verify |
|---|---|---|---|
| `android-build` | Buildozer + GitHub Actions CI specialist for the APK pipeline (shell denied; advisory). | `subagent(agent="android-build", ...)` | frontmatter checked |
| `researcher` | Read-only codebase mapper (Kivy/KivyMD widget trees, KV bindings, yt-dlp pipelines, audio state machines). | `subagent(agent="researcher", ...)` | frontmatter checked |
| `reviewer` | Read-only auditor: threading, audio lifecycle, Android platform assumptions. | `subagent(agent="reviewer", ...)` | frontmatter checked |
| `tester` | Headless verification agent for pytest tests mocking Android APIs, yt-dlp, audio backends. | `subagent(agent="tester", ...)` | frontmatter checked |
| `kivy-mobile-developer` | Antigravity agent definition (`.agents/agents/`), not auto-loaded by OpenCode. | Antigravity only | listed here for parity |
| `agent-team/*` (router, planner, researcher, builder, reviewer) | Standalone multi-agent workspace under `agent-team/`; **not auto-loaded** from the repo root. | `agent-team/run.ps1 task "..."` | `agent-team/README.md` |

---

## 3. Commands (`.opencode/commands/`)

Invoke as `/command-name` in OpenCode. All have frontmatter with a description (checked).

### Coordination
| Command | Use when |
|---|---|
| `/sync` | Session start/after tool switch/before stopping: `sync_status()`, inbox, claims, handoff. |
| `/parallel` | Split a task (`$ARGUMENTS`) into research + implementation + test + audit tracks; launches `@researcher`, `@tester`, `@reviewer`, `@android-build`. |
| `/graphify` | Build/query the persistent knowledge graph (see skill `graphify`). |

### Spec-Driven Development (Spec Kit)
`/speckit.constitution`, `/speckit.specify`, `/speckit.plan`, `/speckit.tasks`,
`/speckit.implement`, `/speckit.clarify`, `/speckit.analyze`, `/speckit.checklist`,
`/speckit.converge` — the standard Spec Kit pipeline (constitution → spec → plan → tasks →
implement, with analysis/clarification gates).

### Assessment & bug pipeline
`/speckit.assess.intake`, `/speckit.assess.define`, `/speckit.assess.research`,
`/speckit.assess.shape`, `/speckit.assess.decide` — idea intake → define → research → shape →
go/clarify/kill gate.
`/speckit.bug.assess`, `/speckit.bug.fix`, `/speckit.bug.test` — bug report → assessment →
fix → verify.

### Git
`/speckit.git.initialize`, `/speckit.git.feature`, `/speckit.git.remote`,
`/speckit.git.validate`, `/speckit.git.commit` — repo init, feature branch, remote detection,
branch-name validation, auto-commit.

---

## 4. Plugins & Hooks (active without invocation)

| Plugin | What it does | Active |
|---|---|---|
| `.opencode/plugins/graphify.js` | Injects a graphify reminder before the first shell command of a session when `graphify-out/graph.json` exists (OpenCode 1 & 2 compatible). | repo-local |
| `~/.config/opencode/plugins/model-auto-fallback.ts` | Global model rate-limit fallback. | global |
| `~/.config/opencode/plugins/tokeneconomizer.ts` | Global TokenEconomizer host integration (micro-skills, tool pruning, loop guard). | global |
| `.githooks/pre-commit` + `commit-msg` | Auto-runs `tools/kb_sync.py sync` on staged code; records `Why:` trailers into `docs/kb/CHANGELOG.md`. Enabled via `git config core.hooksPath .githooks`. | repo-local |

---

## 5. Code Mode / MCP tools

### `melodify-peer-bridge-opencode` (32 tools)
Coordination: `sync_status`, `list_peers`, `peer_status`, `peer_network_status`,
`read_local_inbox`, `send_local_note`, `ask_local_peer`, `ask_peer_agent`, `send_peer_note`,
`read_peer_file`, `claim_workspace`, `release_workspace`, `publish_handoff`, `sync_with_peers`.
Android device: `adb_exec`, `android_devices`, `android_logcat`, `android_apk_summary`,
`android_crash_reports`, `android_media_session`, `android_java_threads`,
`android_debug_attach_info`, `android_capture_perfetto`, `android_app_profile`.
Remote exec/IDE: `git_exec`, `gh_exec`, `ide_status`, `ide_tools`, `ide_call`.
OpenCode chat: `opencode_chat`, `opencode_session_status`, `opencode_session_reset`.
Verify: `python -m pytest tools/peer_bridge/tests/ -q` (also in the CI battery).

### `opencode` (OpenCode management, 10 tools)
`session.move`, `session.rename`, `session.interrupt`, `models`, `worktree_create`,
`worktree_list`, `worktree_remove`, `list_mcp_events`, `list_mcp_resources`,
`read_mcp_resource`. Use `worktree_*` for parallel explorations (Software Factory Rule 10),
`models` to resolve a model name the user mentions.

### Other Code Mode tools
`automation` (create/list/pause one-off or cron jobs), `classify`, `generate_image`,
`generate_video` — use only when the task actually needs them.

### Native tools (always available)
`read`, `write`, `edit`, `glob`, `grep`, `shell`, `webfetch`, `websearch`, `question`,
`skill`, `subagent`, `execute` (Code Mode).

---

## 6. Helper scripts (`tools/`)

| Script | Use when | Verify |
|---|---|---|
| `tools/kb_sync.py` | Sync `docs/kb/` (INDEX/ARCHITECTURE/CHANGELOG); `check-rules` for parity. | `python tools/kb_sync.py check-rules` |
| `tools/check_capabilities.py` | Validate this registry against the actual skill/agent/command tree. | itself; CI step |
| `tools/adb_capture.py` | Binary-safe `adb exec-out screencap` (never PowerShell `>`). | `python tools/android_device_probe.py` |
| `tools/android_device_probe.py` | Probe a connected device (model, API, state). | run against a device |
| `tools/consolidated_device_pass.py` / `device_pass.ps1` | One batched screenshot + logcat device pass. | `tools/device_pass_README.md` |
| `tools/generate_presplash.py` | Regenerate the branded presplash asset. | output PNG exists |
| `tools/run_mutmut_shard.py` | Mutation-test shards (CI only). | CI `mutation.yml` |
| `tools/peer_bridge/` | Peer bridge daemon/MCP stdio/security/sync implementation. | `python -m pytest tools/peer_bridge/tests/ -q` |

---

## 7. Rules files (`.agents/rules/`)

OpenCode does **not** auto-load `.agents/rules/`; `AGENTS.md` is the canonical entrypoint and
references each file. Antigravity auto-loads the directory.

| Rule file | Purpose |
|---|---|
| `.agents/rules/software-factory-rules.md` | 13 Software Factory Rules (anti-slop engineering) + enforcement checklist. |
| `.agents/rules/ponytail.md` | Ponytail ladder: minimalism, reuse-first, never cut validation/security/a11y. |
| `.agents/rules/ui-visual-audit.md` | Stacked heights, hidden-overlay `disabled`, adaptive centering, 4-tier visual audit. |

---

## 8. Machine-specific / local-only

| Item | Location | Note |
|---|---|---|
| TokenEconomizer checkout | `TokenEconomizer/` | Gitignored benchmark/plugin project; not part of the app runtime. |
| `stale_session_microskills` outputs | `.agents/skills/stale_session_*` | Generated locally; gitignored. |
| Antigravity brain history | `~/.gemini/antigravity/brain/...` | Outside the repo; read for prior work context. |
| Peer-bridge state | `~/.gemini/melodify_peer_bridge/` | Shared coordination state for both agents. |

---

*Maintained by the capability check: `python tools/check_capabilities.py`.*
*Last reviewed: 2026-12-12*