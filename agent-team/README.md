# agent-team — Multi-Agent Workspace with Software Factory Rules

A structured workspace for orchestrated software engineering with specialized sub-agents,
Software Factory Rules (Anti-Slop Engineering) baked into global rules, sub-agents, and lifecycle hooks.

Works seamlessly across:
- **OpenCode**: `.opencode/` + `AGENTS.md` at repo root
- **Antigravity**: `.agents/rules/` directory

---

## Quick Reference

```powershell
# Initialize workspace context
.\run.ps1 init

# Start a task — router triages automatically
.\run.ps1 task "Add dark mode toggle to settings screen"

# Run fast verification (lint + targeted tests only; heavy suites in CI)
.\run.ps1 verify

# Print directory tree
.\run.ps1 tree
```

---

## Agents

| Agent | Role | Rules Embedded |
|-------|------|----------------|
| `router` | Triages requests, delegates to specialists | Rule 10 (Context Window Hygiene) |
| `planner` | Breaks tasks into implementation plans | Rule 3 (Plan Before Building), Rule 4 (Align Visually) |
| `researcher` | Gathers codebase context & dependencies | Rule 10 (Context Window Hygiene) |
| `builder` | Implements clean, tested code per plan | Rule 5 (Deterministic Tests), Rule 7 (Feature Flags), Rule 11 (Anti-Slop Manifesto) |
| `reviewer` | Audits diffs for bugs, edge cases, anti-patterns | Rule 2 (Architectural Integrity), Rule 6 (Lint Against Slop), Rule 12 (Human Review Ready) |

---

## Playbooks

| Playbook | Purpose |
|----------|---------|
| `content.md` | SOPs for documentation and technical content workflows |
| `product.md` | SOPs for expected-pain feature specs and rollout flags |
| `growth.md` | SOPs for experiments and telemetry |

---

## Memory

- `memory/MEMORY.md` — Persistent log of architectural decisions and recurring anti-patterns
- Decisions recorded via `DEC-XXX`; open items via `OI-XXX` in `docs/kb/`

---

## Integration Points

- **OpenCode**: Rules enforced via `.opencode/` agent definitions, hooks, settings + `AGENTS.md`
- **Antigravity**: Rules auto-loaded via `.agents/rules/software-factory-rules.md` → YAML frontmatter `trigger: model_decision` (valid values: `always_on`, `model_decision`, `glob`, `manual`; `glob` also requires `globs: "*.ext, ..."`)

---

*Part of Melodify engineering discipline. Last updated: 2026-12-11*
