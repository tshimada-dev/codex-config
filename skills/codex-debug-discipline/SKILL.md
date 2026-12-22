---
name: codex-debug-discipline
description: Diagnose uncertain causes, intermittent failures, performance regressions or conflicting evidence with targeted probes.
---

# Codex Debug Discipline

<!-- workflow-invariant: shared-contract -->
<!-- workflow-invariant: debug-handoff -->

For evaluation, simulation or seeded reproductions, use the specified target or a disposable fixture. Keep the evaluated skill and comparison inputs unchanged. Stop at diagnosis unless edits were requested.

Follow the [shared contract](../../rules/development-workflow.md). For an obvious, low-risk defect, confirm the failing path and go directly to `codex-implementation` for the regression check and repair.

1. Reproduce the reported symptom with the smallest relevant test, trace or replay. Measure performance before changing it. Use disposable fixtures for simulations.
2. If the cause is uncertain, choose a probe with different predicted outcomes for competing explanations. Test one at a time. Use narrow temporary instrumentation and remove it afterward.
3. If reproduction fails, trace the code. Ask for the smallest missing artifact only if neither path can establish the cause. Separate observations from hypotheses.
4. Give `codex-implementation` the cause, failing seam and expected result, or explain the best alternative check. Re-run the original probe and regression check after repair. Use `codex-ui-quality-gate` for UI changes.

Keep only decision-relevant findings. Delegate independent probes only when authorized and useful.
