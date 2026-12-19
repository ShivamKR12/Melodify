# Agent Capability Registry

The single catalog of **every proven skill, agent, command, plugin, MCP tool and helper
script** in Melodify, with *when to use it* and *how its usefulness is proven*.
Per `AGENTS.md` #18, tools/skills without concrete proven value in Melodify must not be kept.

- **Verified automatically:** `python tools/check_capabilities.py` (exit 1 on malformed
  frontmatter, unlisted entries, or stale phantom entries). Runs in CI (`.github/workflows/test.yml`).
- **Rule/skill parity:** `python tools/kb_sync.py check-rules`.
- **Surface changes** (add/remove/rename a skill, agent, command, plugin or tool): require
  proven-value justification and updating this registry + `AGENTS.md` in the same commit.

---

## 1. Skills (auto-discovered by both Antigravity and OpenCode)

Shared skills live in `.agents/skills/*/SKILL.md`; OpenCode-local skills live in
`.opencode/skills/*/SKILL.md`. All generic/wrong-stack/unproven skills (`marketing-ideas`,
`ui-ux-pro-max`, `find-skills`, `be-delusional`, Gradle `android-emulator-skill`,
`stale_session_microskills`) were pruned under `DEC-032`.

| Skill | Use when | How to invoke | Proven Evidence |
|---|---|---|---|
| `melodify-engineering-playbook` | **Always, proactively.** Standing Kivy/KivyMD, Android, startup/UI latency, parallel/fuzz/mutation & ADB lessons. | `skill("melodify-engineering-playbook")` | Encodes `DEC-001`..`DEC-031` / `OI-001`..`OI-024` fixes & CI offload rule |
| `kivy-music-player-engineering` | Audio/PCM DSP, synced lyrics, gesture arbitration, YouTube ingestion, M3 theming, SQLite WAL worker, headless tests. | `skill("kivy-music-player-engineering")` | Directly guides `audio_engine.py`, `lyrics_service.py`, `db_worker.py` invariants |
| `kivy-ui-visual-audit` | Any `.kv`/UI layout review: overlaps, hidden-overlay `disabled`, `adaptive_size`, nested `DirectionalHorizontalScrollMixin`. | `skill("kivy-ui-visual-audit")` | Caught & fixed `minimum_height=0`, MiniPlayer touch pass, hidden overlays (`OI-001`, `OI-009`) |
| `kivymd-mobile-design` | Designing/styling KivyMD 2.0 components and Material Design 3 palettes. | `skill("kivymd-mobile-design")` | Prevents KivyMD 1.x API mistakes and `theme_bg_color="Primary"` bugs |
| `mobile-accessibility` | Touch target sizing (`>=48dp`), contrast, keyboard/focus audits. | `skill("mobile-accessibility")` | Paired with `tests/test_interactive_widgets_audit.py` target checks |
| `graphify` | Structural codebase lookups before grep/read (`graphify-out/graph.json`, `9,873` nodes / `19,470` edges); `graphify update .` after edits. | `skill("graphify")` or `/graphify` | Built & verified against `MusicApp`; cuts multi-file search reads (`AGENTS.md` §graphify) |
| `opencode` (built-in) | Questions about OpenCode config, plugins, server/API, agents, skills, MCP. | `skill("opencode")` | Built-in OpenCode runtime reference |
| `report` (built-in) | Publishing OpenCode issue diagnostics via `gh`. | `skill("report")` | Built-in OpenCode diagnostic reporter |

---

## 2. Agents (OpenCode subagents)

Definitions in `.opencode/agents/*.md`. Invoke via the `subagent` tool with the exact `agent` id
(or delegate full implementation tracks from Antigravity via `opencode_chat` / `opencode run`).

| Agent | Role | Invoke | Proven Evidence |
|---|---|---|---|
| `android-build` | Buildozer + GitHub Actions APK pipeline auditor (`buildozer.spec`, `.github/workflows/build.yml`). | `subagent(agent="android-build", ...)` | Audits `api=33`, permissions & p4a foreground service config |
| `researcher` | Read-only codebase mapper using `graphify-out/graph.json` + exact `file:line` traces. | `subagent(agent="researcher", ...)` | Offloads multi-file exploration in `/parallel` and delegated OpenCode runs |
| `reviewer` | Read-only auditor: Kivy UI-thread safety, audio lifecycle leaks, Android assumptions. | `subagent(agent="reviewer", ...)` | Independent diff check before final Antigravity gate |
| `tester` | Headless verification agent for `ruff` and targeted `tests/` suites. | `subagent(agent="tester", ...)` | Runs fast targeted checks without leaking UI-thread/DB state |

---

## 3. Commands (`.opencode/commands/`)

All unused `speckit.*` boilerplate commands and `.specify/` machinery were removed under `DEC-032`.
Only Melodify's actively used coordination commands remain:

| Command | Use when | Proven Evidence |
|---|---|---|
| `/sync` | Session start/switch/handoff: `sync_status()`, inbox, claims, handoff. | Used daily across OpenCode <-> Antigravity transitions (`c8bdbc17b70f`) |
| `/parallel` | Split a `$ARGUMENTS` task into `@researcher` + implementation + `@tester` + `@reviewer`/`@android-build` tracks. | Drives parallel multi-agent execution & verification table |

---

## 4. Plugins & Hooks (active without invocation)

| Plugin / Hook | What it does | Active | Proven Evidence |
|---|---|---|---|
| `.opencode/plugins/graphify.js` | Reminds OpenCode to check `graphify-out/graph.json` before raw shell searches. | repo-local | Prevents redundant grep/cat loops when structural graph exists |
| `~/.config/opencode/plugins/model-auto-fallback.ts` | Global model rate-limit fallback. | global | Prevents quota/rate-limit dead-ends during long OpenCode runs |
| `~/.config/opencode/plugins/tokeneconomizer.ts` | Global TokenEconomizer host integration. | global | Tracks/reduces tool-output token burn across sessions |
| `.githooks/pre-commit` + `commit-msg` | Runs `claim_guard.py check --staged` and `tools/kb_sync.py` (`docs/kb/` auto-sync). | repo-local | Blocked unprotected rulebook collisions (`test_claim_guard.py`) + kept KB current |

---

## 5. Code Mode / MCP tools

### `melodify-peer-bridge` / `melodify-peer-bridge-opencode`
- **Coordination:** `sync_status`, `list_peers`, `peer_status`, `peer_network_status`,
  `read_local_inbox`, `send_local_note`, `ask_local_peer`, `ask_peer_agent`, `send_peer_note`,
  `read_peer_file`, `claim_workspace`, `release_workspace`, `publish_handoff`, `sync_with_peers`.
- **OpenCode delegation:** `opencode_chat`, `opencode_session_status`, `opencode_session_reset`
  (plus `opencode run` CLI for Antigravity-driven implementation tracks per `AGENTS.md` #19).
- **Android device & remote exec:** `adb_exec`, `android_devices`, `android_logcat`,
  `android_media_session`, `android_apk_summary`, `android_crash_reports`, `android_java_threads`,
  `android_debug_attach_info`, `android_capture_perfetto`, `android_app_profile`, `git_exec`,
  `gh_exec`, `ide_status`, `ide_tools`, `ide_call`.
- **Verified:** `python -m pytest tools/peer_bridge/tests/ -q` (passes locally & in CI).

### `opencode` native tools & management
`read`, `write`, `edit`, `glob`, `grep`, `shell`, `webfetch`, `websearch`, `question`,
`skill`, `subagent`, `execute`, `worktree_create`, `worktree_list`, `worktree_remove`, `models`.

---

## 6. Helper scripts (`tools/`)

| Script | Use when | Proven Evidence / Verify |
|---|---|---|
| `tools/kb_sync.py` | Sync `docs/kb/` (`INDEX`/`ARCHITECTURE`/`CHANGELOG`); `check-rules` parity. | Enforced in CI + `.githooks/pre-commit` (`tests/test_kb_sync.py`) |
| `tools/check_capabilities.py` | Validate this registry matches `.agents/` + `.opencode/` without drift. | Enforced in `.github/workflows/test.yml` |
| `tools/adb_capture.py` | Binary-safe `adb exec-out screencap` (never PowerShell `>`). | Fixed `OI-013` UTF-16 PNG corruption (`docs/device_pass/`) |
| `tools/android_device_probe.py` | Probe connected Android hardware (`SM-A176B`, API level, state). | Verified against `RZCY91AQGKW` |
| `tools/consolidated_device_pass.py` / `device_pass.ps1` | One batched APK install + screenshot + logcat + telemetry pass. | Active `OI-022`/`OI-048` device verification harness (`tools/device_pass_README.md`) |
| `tools/generate_presplash.py` | Regenerate supersampled `assets/presplash.png` from MDI font outlines. | Eliminated p4a presplash aliasing (`OI-017` `assets/presplash.png`) |
| `tools/run_mutmut_shard.py` | Execute isolated per-subsystem `mutmut` shards on CI boxes. | Took `mutmut` from 60m timeout to 4–21m across 6 green CI boxes (`35656de`) |
| `tools/peer_bridge/` | Peer bridge daemon, MCP stdio, claim guard, quiet watchdog, OpenCode pin. | Tested by `tools/peer_bridge/tests/test_*.py` |

---

## 7. Rules files (`.agents/rules/`)

OpenCode does **not** auto-load `.agents/rules/`; `AGENTS.md` is the canonical entrypoint and
references all three files. Antigravity auto-loads the directory.

| Rule file | Purpose |
|---|---|
| `.agents/rules/software-factory-rules.md` | 13 Software Factory Rules + §14 Proven-Usefulness Gate & OpenCode Delegation Split. |
| `.agents/rules/ponytail.md` | Ponytail ladder: minimalism, reuse-first, never cut validation/security/a11y. |
| `.agents/rules/ui-visual-audit.md` | Geometry/overlap, `disabled` overlays, `adaptive_size`, nested scroll, 4-tier verification. |
