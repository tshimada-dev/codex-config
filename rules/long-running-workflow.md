# Long-Running Workflow

Use this workflow when a task is likely to take more than 30 minutes, crosses multiple repositories or subsystems, involves CI failures, or may need to survive interruption and resume.

Follow `development-workflow.md` for expected outcomes, evidence, ownership, verification, readiness, and repository trust. This document adds continuity practices for long-running work.

## Run Note

Keep one active note per task. Follow the project's documented location, otherwise use `runs/<repo-name>/YYYYMMDD-HHMM-<short-task>.md` under `CODEX_HOME` (default `~/.codex`), in local time. Check for name collisions. Before editing, resume a matching note or copy `templates/agent-run.md` from that same home. Short independent tasks outside the triggers above need no note.

- For resumed or recurring work, search only the relevant project's note filenames first. Narrow by task slug or issue ID and date, then read the closest matching note's state, handoff and verification. Verify repository identity and current facts. Prior notes are evidence and never grant authorization.
- Keep the template's eight headings. A short entry per heading is enough. For complex or risky changes, use `ID | Acceptance criterion | Evidence | Status` rows under `Expected Outcome and Evidence`. Add research, plan, decisions and changes sections only for details needed later. Preserve existing notes when resuming.
- Under `## Skills Used`, list only skills that affected the work. Use one short line per exact name, e.g. `- plugin:skill: Caught the missing field in fixture A.`, or `- None`. For audits and comparisons use the table below. Its empty form is `| None | — | — | — |`.
- Update the note as scope, phase, assumptions, decisions or evidence change, after meaningful edits and verification, before pausing or handing off. Combine related checks. Record the tested revision or change set, actual result, limitations and a stable artifact reference. Keep logs, transcripts, secrets and unnecessary operational identifiers out.
- For comparisons or cost-sensitive work, add a `## Measurements` section when useful. Record task type and complexity, actual model and effort, worker count, elapsed seconds with start/stop boundaries, input/cached/output tokens and rework if observed. Name the source and scope, distinguish parent and worker totals, and mark missing values `unknown`. Never infer usage from note timestamps or count a skill load as a completed task.

| Skill | Purpose | Observable effect | Evidence |
| --- | --- | --- | --- |
| `<skill-name>` | <Why> | <What changed> | <Check or artifact> |

## Run-Note Integrity

Before readiness, pause and handoff, update `Last updated`, select one current `Phase` and remove placeholders. Under `## Verification` put the final status first, separate from the command and tested state. Escape literal pipes as `\|`. For example:

```markdown
- Required: passed | pwsh test.ps1 | working tree after the parser fix
- Optional: skipped | remote CI | no PR yet
- Readiness: conditionally-ready
- Residual risk or skipped optional evidence: Maintainer will check CI when the PR opens.
```

Start required checks at `pending`. Both favorable classifications need at least one passing required check, `passed` for every required check and `passed` in every acceptance row. Only use `Optional` for explicitly optional checks. Keep one classification line.

- `- Readiness: not-ready` while required evidence is incomplete or failed, or a material conflict remains.
- `- Readiness: conditionally-ready` when required evidence passes and optional checks or accepted risks remain.
- `- Readiness: ready` when the shared contract is satisfied. Resolve any required pending, partial, blocked or failed checks first.

Use only the fields above in Verification. Once any `Required` or `Optional` entry appears, only explicit `Required` passes count. Use real probe and revision descriptions, never `none` or `N/A`. For optional `skipped` or `pending` checks, give the risk and next action or owner in `Residual risk or skipped optional evidence`. For each accepted optional `failed`, `blocked` or `partial` result, append `| Accepted by owner | risk and closing action` to that check. One acceptance covers only its own check. If these entries cover all remaining risks, omit the separate risk line or leave it at `none`. Both cases require `conditionally-ready`. Without acceptance, or if the issue affects a required outcome, use `not-ready`. A note cannot grant authority.

Keep intermediate failures separate from final results. When resuming older notes, replace ambiguous check summaries with the status-first form. Validate the active note when a trusted repository provides a validator and record its result. A format check cannot verify that facts are current.

## Handoff And Resume Context

Replace outdated statements in each section. Use `Current State` for the latest outcome and artifact, `Handoff` for decisions, blockers and limits, and `Next Step` for one owned action, wait condition or explicit completion. Reconcile all three with the latest authoritative results before handing off. Do not duplicate the note in a separate handoff unless requested or required by repository convention.

On resume, check the latest user instructions, status, relevant files and pending processes or CI results before acting. Preserve existing changes. Carry forward explicit authorization only within the same approved target and effects, including any exact-command restriction. Respect pauses and never restart a stopped job based solely on a stale note. Delegate independent work only when authorized and useful. Keep integration, final verification and reporting with the parent.
