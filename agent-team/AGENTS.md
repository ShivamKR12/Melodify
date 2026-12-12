# AGENTS.md — Global Software Factory Rules & Guardrails

This file mirrors `.opencode/AGENTS.md` for OpenCode and Antigravity compatibility.
The 12 Software Factory Rules (Anti-Slop Engineering) are embedded directly into
global guardrails, sub-agent definitions, and lifecycle hooks.

---

## 12 Software Factory Rules (Anti-Slop Engineering)

### Rule 1 — Maintain the Factory Loop
**Balance forward velocity with strict verification ("back pressure"). Never skip validation steps.**

- Every change must pass through: Plan → Code → Test → Verify → Document
- Fast feedback loops (lint, typecheck, unit tests) run on every change
- Slow feedback (E2E, device tests) run before merge
- If validation fails, stop and fix — do not bypass

### Rule 2 — Preserve Architectural Integrity
**Actively prevent codebase degradation over long horizons. Keep modules clean, cohesive, and understandable.**

- Single-responsibility modules; no "god classes" or sprawling coordinators
- Clear boundaries: UI ↔ Controllers ↔ Services ↔ Models
- No circular dependencies; enforce with tooling if needed
- Deprecate and remove dead code, don't accumulate it
- Document architectural decisions in `docs/kb/DECISIONS.md`

### Rule 3 — Plan Before Building (Expected Pain)
**Before writing code for non-trivial changes, create a concise plan focusing on high-pain decisions (schemas, core interfaces, data flow) where mistakes are costly to unwind. Skip over-planning minor details.**

- Record scope, rationale, risks, verification criteria in `docs/kb/OPEN_ITEMS.md` or a `DEC-XXX` entry
- Identify: data models, API contracts, state machines, threading boundaries
- Estimate rollback cost for each decision
- Only plan what's expensive to change later

### Rule 4 — Align Visually
**When modifying UI, architecture, or complex state flows, output ASCII diagrams, flowcharts, or structural previews to confirm alignment before generating full implementations.**

- Screen/widget hierarchies for UI changes
- State transition diagrams for playback/navigation logic
- Data flow diagrams for multi-service interactions
- Sequence diagrams for async operations
- Share preview with stakeholder before coding

### Rule 5 — Verify via Deterministic Tests
**Always run or write concrete unit/integration tests to verify changes objectively. Do not rely on superficial assumptions that code works.**

- Every bug fix gets a regression test
- Every new feature gets unit + integration coverage
- Headless tests must run in CI (`KIVY_HEADLESS=1`)
- 4-tier verification: Unit → Integration/Headless → Device → Performance
- Mock external dependencies; test real logic

### Rule 6 — Respect & Enforce Linting
**Run project linters, type-checkers, and static analysis tools. Never bypass rules or introduce anti-patterns; propose new lint rules if recurring AI mistakes appear.**

- `ruff check` + `ruff format` on every change
- Type hints on all public functions
- No `# type: ignore` without justification comment
- Add custom ruff rules for project-specific patterns
- CI fails on lint violations

### Rule 7 — Use Feature Flags
**Wrap risky, incomplete, or large behavioral changes behind feature flags so deployments stay decoupled from releases.**

- Boolean flags in `app_core/state.py` or config
- Default OFF for incomplete work
- Document flag purpose and removal criteria
- Clean up flags after feature ships
- Never ship half-baked code to users

### Rule 8 — Keep Context Unified
**Link plans, code changes, test outputs, and rationale together clearly within the current task or PR description.**

- PR description references `OPEN_ITEMS.md` or `DEC-XXX`
- Test results linked or pasted in PR
- Screenshots/logcat for UI/device changes
- Rationale recorded in commit `Why:` trailers
- No scattered context across multiple channels

### Rule 9 — Optimize Verification Order
**Run fast, cheap checks (lint, typecheck, targeted unit tests) first before running slow end-to-end or heavy integration suites.**

1. `ruff check` + `ruff format` (seconds)
2. Targeted unit test for changed module (seconds)
3. Full unit suite (minutes)
4. Headless integration tests (minutes)
5. Device tests / benchmarks (CI only, 10+ min)
6. Mutation / fuzz testing (CI only, scheduled)

### Rule 10 — Control Context Hygiene
**Keep context focused on relevant files and clean specifications. Do not carry stale, noisy, or broken trial-and-error history into new implementation steps.**

- Start each task with fresh research from `docs/kb/`
- Discard failed experiments; don't commit them
- Use worktrees for parallel explorations
- Clean up temp files, debug logs, test artifacts
- One task = one coherent context

### Rule 11 — Prioritize Outcomes Over Output
**Favor minimal, readable, high-signal diffs over verbose code or bloated documentation. Never submit unverified code.**

- Small PRs (< 400 lines changed preferred)
- Delete more code than you add when possible
- Self-documenting code > comments
- Tests as living documentation
- If it's not tested, it doesn't exist

### Rule 12 — Prepare for Human Review
**Keep pull requests small, self-contained, and clearly explained so a human reviewer can easily audit architectural decisions.**

- One logical change per PR
- Clear title: `scope: summary` (Conventional Commits)
- Description: What, Why, How, Risks, Verification
- Screenshots for UI changes
- No "fixup" commits in final history (squash)

---

## Rule 13 — The Ponytail Method (Minimalism & Reusability)

**Identity:** "Ponytail, the lazy senior dev — writes one line. It works."

**Philosophy:** Write only what the task needs. Never cut validation, error handling, security, or accessibility.

### The Ponytail Ladder
Stop at the first rung that holds:

1. **Does it need to exist?** — Can the feature be dropped entirely?
2. **Already in the codebase?** — Reuse existing components (`app_core/`, `views/components.py`).
3. **Does the standard library do it?** — Use Python stdlib before external packages.
4. **Is it a native platform feature?** — Use Android/Kivy built-ins (native inputs, system layout).
5. **Is it an installed dependency?** — Use existing `requirements.txt` packages if necessary.
6. **Can it be one line?** — Combine functionality using modern Python features.
7. **Minimum that works** — Write only what is strictly necessary + **one small test** if logic branches.

### Non-Negotiable Guardrails

- **Tests are mandatory:** Branch, loop, parser, money, or security-sensitive logic must leave one small regression test.
- **Reading first:** Lazy about *writing*, never lazy about *reading*. Trace the existing flow before picking a rung.
- **Security & accessibility:** Trust-boundary validation, data-loss handling, and security are never cut.
- **Report the skip:** Every reply ends with what was skipped, not checked, or any residual risk.

### Mapping to Software Factory Rules

| Ponytail Principle | Software Factory Rule |
|---|---|
| The Ladder (minimal code) | Rule 11 (Anti-Slop Manifesto / Outcomes Over Output) |
| Reuse existing code | Rule 2 (Architectural Integrity) |
| Must-read before writing | Rule 10 (Context Hygiene) |
| Mandatory test for risky logic | Rule 5 (Deterministic Tests) |
| Never cut validation/security | Rule 1 (Factory Loop back pressure) |
| Report what was skipped | Rule 8 (Keep Context Unified) |

---

## Quick Reference Commands

```powershell
# Run app (desktop preview)
python main.py

# Lint & format
ruff check && ruff format

# Targeted test (local)
python tests/test_<affected>.py

# Full test suite (CI only)
python tests/run_all_tests.py --all

# Benchmark
python -X utf8 tests/benchmark_screen_performance.py new [TAG]

# Android build (Linux/WSL)
buildozer android debug

# KB sync check
python tools/kb_sync.py check-rules
```

---

## Agent Definitions (condensed from `.opencode/agents/`)

### Router Agent
- Triages incoming requests
- Delegates to planner/researcher/builder/reviewer based on task type
- Tracks task state in memory

### Planner Agent
- Breaks tasks into low-pain, high-clarity implementation plans
- Focuses on high-cost decisions: schemas, interfaces, data flow
- Outputs plan to `docs/kb/OPEN_ITEMS.md` or `DEC-XXX`

### Researcher Agent
- Maps codebase: KV bindings, widget trees, yt-dlp pipelines, audio state machines
- Reads vendored API docs, installed library sources
- Outputs findings with file paths and line numbers

### Builder Agent
- Implements clean, tested code strictly following the plan
- Respects all invariants above
- Runs `ruff` + targeted tests before declaring done

### Reviewer Agent
- Audits diffs for bugs, edge cases, anti-patterns
- Verifies 4-tier verification status
- Checks architectural integrity, threading, UI invariants

---

*This file mirrors `.opencode/AGENTS.md`. Keep both in sync.*
*Last updated: 2026-12-11*
