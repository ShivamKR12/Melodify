---
name: be-delusional
description: A skill from Attention Heads that takes any task or improvement idea and cranks the target up by an order of magnitude—turning tame, incremental requests into bold, concrete, verifiable prompts. Inspired by Lauren Tan (@poteto): "your prompts should feel a little delusional"
---

# Be Delusional

This skill transforms modest improvement requests into aggressive, measurable, high-leverage targets by applying a systematic 4-step framework.

## The Delusional Framework

Before rewriting any prompt, the skill lays out **four things**:

1. **The Tame Ceiling** — What modest, local-minimum improvement your current prompt is implicitly settling for.
2. **The Order-of-Magnitude Lever** — How to push the same axis by 10×–100× (quantitative leap, radical subtraction, total systematization, or exhaustive proof/counterexample).
3. **The Hard Invariant** — The non-negotiable guardrail that stops the aggressive target from cutting corners or breaking behavior.
4. **The Proof Bar** — The objective benchmark, test suite, diff metric, or ceiling proof that verifies success.

Then it rewrites your prompt to ask for exactly that, and stops so you can review it before running.

## Core Philosophy

> "Your prompts should feel a little delusional."
> — Lauren Tan (@poteto)

Examples of delusional thinking:
- "Make this 100× faster"
- "Delete half the codebase without breaking anything"
- "Turn every bug we've ever fixed into a property test"
- "Find all implicit invariants, formally prove them or find counterexamples"

## Usage

### Invocation

Call the skill with any task or improvement idea:

```
/be-delusional Speed up our CI test suite—it takes about 12 minutes right now.
/be-delusional Clean up the legacy billing module so it's easier to maintain.
/be-delusional Add regression tests for the race condition we just fixed in the queue worker.
/be-delusional Optimize the cold startup time of the Melodify app.
/be-delusional Reduce the APK size.
```

### Output

The skill returns a structured analysis:

```
## Delusional Analysis: [Original Request]

### Tame Ceiling
[What you're implicitly settling for]

### Order-of-Magnitude Lever
[How to 10x-100x the target]

### Hard Invariant
[Non-negotiable guardrail]

### Proof Bar
[Objective verification standard]

---

## Rewritten Prompt
[The delusional version of your request, ready to execute]
```

## Three Additional Rules (Mandatory)

### Rule 1: Prove the Ceiling
**If you claim something is the ceiling, you must prove it.**
- No unsubstantiated assertions about "maximum possible" performance
- Provide empirical evidence, theoretical bounds, or prior art
- "It can't be faster because X" requires demonstrating X is fundamental, not incidental

### Rule 2: No Touching the Tests
**Tests are the contract, not the implementation.**
- Do not modify, remove, or weaken existing tests to make targets achievable
- If a target breaks tests, the target is wrong or the implementation is wrong
- New tests may be added; existing tests are immutable

### Rule 3: Time Everything
**Every operation, every path, every variant must be measured.**
- Cold startup, warm startup, hot reload
- CI pipeline stages individually
- Each screen navigation, each audio buffer fill, each DB query
- Report: mean, median, p95, p99, variance
- No "feels faster" — only numbers

## Delusional Levers (The 4 Categories)

| Lever Type | Description | Example Transformation |
|------------|-------------|------------------------|
| **Quantitative Leap** | 10×-100× the metric | "12 min CI → 7 sec CI" |
| **Radical Subtraction** | Delete 50%+ code while preserving behavior | "Remove 50% of `main.py` by extracting coordinators" |
| **Total Systematization** | Replace ad-hoc with exhaustive, generated, or proven | "Every bug → property test; every config → schema" |
| **Exhaustive Proof/Counterexample** | Formal verification or systematic falsification | "Prove no deadlocks in audio pipeline; find all invariant violations" |

## Application to Melodify Context

### Common Targets for Delusional Treatment

| Current Reality | Tame Ceiling | Delusional Target | Hard Invariant | Proof Bar |
|-----------------|--------------|-------------------|----------------|-----------|
| Cold startup ~3-5s | "Optimize imports" | **<500ms cold startup** | Zero mock content, real audio pipeline | `benchmark_screen_performance.py` + device |
| CI ~8-10 min | "Parallelize tests" | **<60s full suite (unit+integration+mutation)** | All 4 verification tiers pass | GitHub Actions `ubuntu-22.04` wall time |
| APK ~50-60 MB | "Strip debug symbols" | **<15 MB release APK** | Full feature parity, Play Store compliant | `aapt dump badging` + device install |
| Audio latency ~200ms | "Tune buffer sizes" | **<20ms tap-to-audio** | No underruns, no pitch shift | Perfetto trace + audio loopback measurement |
| 1,906 tests passing | "Add more tests" | **100% mutation kill rate + 0 flaky** | No test modifications | `mutmut run` unbounded + 100× Hypothesis |
| Manual UI verification | "Screenshot comparison" | **Automated visual regression <1px diff** | No `minimum_height`, explicit stacked heights | Headless KV geometry + device screenshot diff |
| Single-threaded DB | "Add indexes" | **Lock-free reads, <1ms p99 write** | WAL + single-writer, ACID | `telemetry_service.py` latency histograms |

## Integration with Existing Skills

This skill complements:
- **`melodify-engineering-playbook`** — Standing lessons, debugging patterns, performance rules
- **`kivy-ui-visual-audit`** — Automated geometry verification for delusional UI targets
- **`android-emulator-skill`** — Device-level proof bars for Android targets
- **`kivy-music-player-engineering`** — Audio pipeline, DSP, and playback engineering depth

## Anti-Patterns (What This Skill Rejects)

- ❌ "Make it faster" → ✅ "Reduce cold startup from 3.2s to 0.3s (10×) with proof"
- ❌ "Clean up code" → ✅ "Delete 400 lines from `main.py` by extracting 5 coordinators, zero test changes"
- ❌ "Fix flaky tests" → ✅ "Prove zero flakiness across 1000 CI runs or find the invariant violation"
- ❌ "Reduce APK size" → ✅ "Ship 12 MB APK with full feature parity, verified on API 21-34"
- ❌ "Add tests" → ✅ "Achieve 100% mutation kill rate + property tests for every fixed bug"

## Execution Guardrails

When the rewritten prompt is executed:
1. **Baseline first** — Capture current metrics before any change
2. **Single-variable changes** — One lever at a time, measured
3. **Reversible steps** — Each change must be independently revertible
4. **Proof before merge** — CI must pass the Proof Bar; no "follow-up PR" handwaving

---

*Skill installed from: https://github.com/DannyMac180/skills/tree/main/be-delusional*
*Adapted for Melodify with mandatory rules: Prove the Ceiling, No Touching Tests, Time Everything*