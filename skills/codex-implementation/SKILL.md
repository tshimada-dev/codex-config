---
name: codex-implementation
description: Make scoped code or file changes, including known fixes, refactoring and approved plans, with focused regression evidence.
---

# Codex Implementation

<!-- workflow-invariant: shared-contract -->
<!-- workflow-invariant: implementation-test-first -->

Own durable edits under the [shared contract](../../rules/development-workflow.md). Reuse known scope, active instructions and valid evidence. For a clear edit, pair one expected outcome with one focused check and proceed.

- Use `codex-repo-scout` only for unresolved boundaries. Use `codex-debug-discipline` for uncertain causes. For a known defect, confirm the failing path directly.
- Make a focused check fail for the expected reason first when practical. Otherwise explain the constraint and choose a credible probe. Follow the nearest local pattern and cover affected consumers.
- Recheck the changed behavior, run `codex-ui-quality-gate` for UI work and inspect the final diff for unrelated churn or leftover probes. Report evidence for each outcome and material gaps.
