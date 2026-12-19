---
id: software-factory-rules
name: "Software Factory Rules (Anti-Slop Engineering)"
description: "Core engineering principles for maintaining code quality, architectural integrity, and verification discipline across all tasks."
trigger: model_decision
priority: high
version: "1.0.0"
---

# Software Factory Rules (Anti-Slop Engineering)

These rules enforce a disciplined engineering workflow that balances forward velocity with strict verification. They apply to all feature work, refactoring, bug fixes, and code generation tasks.

---

## 1. Maintain the Factory Loop
**Balance forward velocity with strict verification ("back pressure"). Never skip validation steps.**

- Every change must pass through: Plan → Code → Test → Verify → Document
- Fast feedback loops (lint, typecheck, unit tests) run on every change
- Slow feedback (E2E, device tests) run before merge
- If validation fails, stop and fix — do not bypass

---

## 2. Preserve Architectural Integrity
**Actively prevent codebase degradation over long horizons. Keep modules clean, cohesive, and understandable.**

- Single-responsibility modules; no "god classes" or sprawling coordinators
- Clear boundaries: UI ↔ Controllers ↔ Services ↔ Models
- No circular dependencies; enforce with tooling if needed
- Deprecate and remove dead code, don't accumulate it
- Document architectural decisions in `docs/kb/DECISIONS.md`

---

## 3. Plan Before Building (Expected Pain)
**Before writing code for non-trivial changes, create a concise plan focusing on high-pain decisions (schemas, core interfaces, data flow) where mistakes are costly to unwind. Skip over-planning minor details.**

- Record scope, rationale, risks, verification criteria in `docs/kb/OPEN_ITEMS.md` or a `DEC-XXX` entry
- Identify: data models, API contracts, state machines, threading boundaries
- Estimate rollback cost for each decision
- Only plan what's expensive to change later

---

## 4. Align Visually
**When modifying UI, architecture, or complex state flows, output ASCII diagrams, flowcharts, or structural previews to confirm alignment before generating full implementations.**

- Screen/widget hierarchies for UI changes
- State transition diagrams for playback/navigation logic
- Data flow diagrams for multi-service interactions
- Sequence diagrams for async operations
- Share preview with stakeholder before coding

---

## 5. Verify via Deterministic Tests
**Always run or write concrete unit/integration tests to verify changes objectively. Do not rely on superficial assumptions that code works.**

- Every bug fix gets a regression test
- Every new feature gets unit + integration coverage
- Headless tests must run in CI (`KIVY_HEADLESS=1`)
- 4-tier verification: Unit → Integration/Headless → Device → Performance
- Mock external dependencies; test real logic

---

## 6. Respect & Enforce Linting
**Run project linters, type-checkers, and static analysis tools. Never bypass rules or introduce anti-patterns; propose new lint rules if recurring AI mistakes appear.**

- `ruff check` + `ruff format` on every change
- Type hints on all public functions
- No `# type: ignore` without justification comment
- Add custom ruff rules for project-specific patterns
- CI fails on lint violations

---

## 7. Use Feature Flags
**Wrap risky, incomplete, or large behavioral changes behind feature flags so deployments stay decoupled from releases.**

- Boolean flags in `app_core/state.py` or config
- Default OFF for incomplete work
- Document flag purpose and removal criteria
- Clean up flags after feature ships
- Never ship half-baked code to users

---

## 8. Keep Context Unified
**Link plans, code changes, test outputs, and rationale together clearly within the current task or PR description.**

- PR description references `OPEN_ITEMS.md` or `DEC-XXX`
- Test results linked or pasted in PR
- Screenshots/logcat for UI/device changes
- Rationale recorded in commit `Why:` trailers
- No scattered context across multiple channels

---

## 9. Optimize Verification Order
**Run fast, cheap checks (lint, typecheck, targeted unit tests) first before running slow end-to-end or heavy integration suites.**

1. `ruff check` + `ruff format` (seconds)
2. Targeted unit test for changed module (seconds)
3. Full unit suite (minutes)
4. Headless integration tests (minutes)
5. Device tests / benchmarks (CI only, 10+ min)
6. Mutation / fuzz testing (CI only, scheduled)

---

## 10. Control Context Hygiene
**Keep context focused on relevant files and clean specifications. Do not carry stale, noisy, or broken trial-and-error history into new implementation steps.**

- Start each task with fresh research from `docs/kb/`
- Discard failed experiments; don't commit them
- Use worktrees for parallel explorations
- Clean up temp files, debug logs, test artifacts
- One task = one coherent context

---

## 11. Prioritize Outcomes Over Output
**Favor minimal, readable, high-signal diffs over verbose code or bloated documentation. Never submit unverified code.**

- Small PRs (< 400 lines changed preferred)
- Delete more code than you add when possible
- Self-documenting code > comments
- Tests as living documentation
- If it's not tested, it doesn't exist

---

## 12. Prepare for Human Review
**Keep pull requests small, self-contained, and clearly explained so a human reviewer can easily audit architectural decisions.**

- One logical change per PR
- Clear title: `scope: summary` (Conventional Commits)
- Description: What, Why, How, Risks, Verification
- Screenshots for UI changes
- No "fixup" commits in final history (squash)

---

## 13. Apply the Ponytail Ladder (Minimalism & Reusability)
**Before writing code, climb the ladder and stop at the first rung that holds.**

1. Does it need to exist?
2. Already in this codebase? (reuse)
3. Does the standard library do it?
4. Is it a native platform feature?
5. Is it an installed dependency?
6. Can it be one line?
7. Only then: the minimum that works + one small test if it has logic.

**Lazy, not negligent:** trust-boundary validation, data-loss handling, security, error handling,
and accessibility are never cut. Logic with a branch, loop, parser, money, or security leaves
one small test behind. Every reply ends with what was skipped or not checked.

See [`.agents/rules/ponytail.md`](ponytail.md) for the full discipline, commands and mapping.

---

## 14. Proven-Usefulness Gate & Dual-Agent Role Split
**Never keep or add tools, skills, commands, or scripts whose concrete usefulness to Melodify is unproven.**

- **Keep only proven essentials:** every skill/tool in `docs/kb/CAPABILITIES.md` must cite real Melodify bugs fixed, CI/device passes, or active token/speed savings — prune generic SaaS/React/Gradle boilerplate and dead experiments.
- **Token-saving OpenCode delegation (`AGENTS.md` #19):** delegate multi-file edits, refactors, KV/UI updates, test writing, and broad codebase searches to OpenCode (`opencode_chat` or `opencode run`); Antigravity plans, reviews `git diff`, watches CI, and verifies physical device evidence. Small 1–2 file fixes stay direct.

---

## Enforcement Checklist (Pre-Commit / Pre-Push)

| Check | Tool | Required |
|-------|------|----------|
| Lint & Format | `ruff check && ruff format --check` | ✅ |
| Type Hints | `pyright` / `mypy` (if configured) | ✅ |
| Targeted Tests | `python tests/test_<changed>.py` | ✅ |
| Commit Message | Conventional Commits + `Why:` trailer | ✅ |
| KB Sync | `tools/kb_sync.py check-rules` | ✅ |
| No Debug Code | grep for `print(`, `pdb`, `breakpoint()` | ✅ |

---

## Integration Notes

- **Antigravity**: Rules auto-loaded via `GEMINI.md` §20–§25
- **OpenCode**: Place in `.agents/rules/` for auto-discovery
- **CI**: `.github/workflows/test.yml` enforces lint, tests, KB parity
- **Git Hooks**: `.githooks/pre-commit` runs `ruff` + `kb_sync.py`
- **Skills**: Complements `melodify-engineering-playbook` and `kivy-ui-visual-audit`

---

*Last updated: 2026-12-11*
*Part of Melodify engineering discipline*