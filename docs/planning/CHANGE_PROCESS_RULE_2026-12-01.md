# Plan — Mandatory change-process rule (2026-12-01)

## 1. Research
- Read current `AGENTS.md` (Gotchas) and `GEMINI.md` (§1–§25) in the new `Melodify/` workspace.
- Found an existing partial rule ("Research/plan first" for non-trivial changes) in `AGENTS.md` only; no end-to-end process rule existed in the binding engineering doc.
- Confirmed working tree had unrelated changes (`.github/workflows/build.yml`, `docs/handoff/`) belonging to other work — left untouched.

## 2. Plan
- Scope: documentation only — encode the full loop **research → plan → code → unit tests → deployment → physical testing (optional) → repeat** as a standing rule for *every* change.
- Files: `AGENTS.md` (replace partial bullet with a dedicated section), `GEMINI.md` (new §26), and this plan file.
- Risks: none to app behavior; ensure no contradiction with existing 4-tier verification (§11/§20–§25) or the recurring failure patterns.
- Rollback: revert the three files.

## 3. Code
- `AGENTS.md`: added "Change process (mandatory for every change)" section with 7 ordered stages and an exit rule.
- `GEMINI.md`: added §26 with the same rule, cross-referenced to architecture/verification sections.

## 4. Unit tests
- Not applicable: no app code, KV, config, or tests were changed; the rule itself governs future code changes. Full `tests/run_all_tests.py` will be run with the next code change as required by §4 of the new process.

## 5. Deployment
- Documentation-only; no build or install required. Commit with `docs(process):` scope when the user requests a commit.

## 6. Physical testing
- Physical testing not performed (documentation-only change; no device-observable behavior changed).

## 7. Repeat
- Next code change starts at research with this rule in force; findings from tests/deployment/device will be appended here or in a new planning file.
