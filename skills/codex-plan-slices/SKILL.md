---
name: codex-plan-slices
description: Plan engineering work that needs explicit dependency ordering, ownership boundaries, or risk-controlled slices, or when the user requests a plan or task breakdown.
---

# Codex Plan Slices

Use this skill to convert broad work into ordered, verifiable slices. Prefer vertical slices that deliver observable behavior over horizontal layer-only tasks.

A change touching several files does not by itself need this skill. Handle small, coherent edits directly unless the user asks for a plan or dependency/risk decisions require explicit decomposition.

## Shared Development Contract

<!-- workflow-invariant: shared-contract -->
<!-- workflow-invariant: acceptance-evidence -->

Read and follow [`../../rules/development-workflow.md`](../../rules/development-workflow.md) before planning development work. Plans trace the shared expected outcome to implementation slices and evidence without duplicating the contract.

## Composition

Use when the work is broad enough to need explicit slices, usually after `codex-repo-scout` if repository context is missing. Hand off to `codex-implementation` for actual edits. For bugs, let `codex-debug-discipline` find the cause before slicing implementation work.

## Planning Steps

1. State the objective and non-goals.
2. List constraints from the user, repo, branch, tests, and external systems.
3. Draft candidate slices, then challenge the initial decomposition before accepting it:
   - check whether slices optimize isolated files or components at the expense of the system-level outcome
   - identify cross-cutting invariants, duplicated ownership, and temporary solutions that would become long-term liabilities
   - compare immediate implementation cost with maintenance, extension, operational, and migration costs
   - keep the analysis proportional to the task and avoid speculative architecture for hypothetical future needs
4. Finalize the slices. Each slice must have:
   - intent
   - write scope
   - dependencies
   - applicable acceptance criteria identified with stable IDs such as `AC1`
   - named focused evidence for each applicable acceptance criterion
   - risk
   Keep acceptance IDs stable when revising the plan. If an acceptance criterion spans slices, identify which slice supplies each part of its evidence and where the criterion is finally closed.
5. Mark slices as:
   - `serial`: depends on earlier work or shares files.
   - `parallel-safe`: disjoint write scope and no ordering dependency.
   - `human-decision`: blocked on product, design, security, or external access.
6. Keep parent-owned work explicit: integration, final verification, release judgment, and user report.

## Subagent Rules

Use subagents when authorized and a bounded assignment can run independently alongside useful parent work. File count alone is not a reason to delegate.

Skip subagents for tiny edits, single-file linear changes, urgent blocking work, unavailable tooling, or when the user asks not to use them.

Use the runtime's supported options and applicable delegation policy. Give each worker its task, dependencies, allowed files, acceptance criteria and checks. Separate write scopes or serialize dependent edits. Protect existing changes.

Ask for findings with paths, changed files, verification results and remaining risks. The parent integrates the results and owns final verification and release decisions. Use the available completion controls only when follow-up is unnecessary. If delegation is unavailable, complete the slices in dependency order.

## Plan Artifact

The plan is a workflow and evidence artifact owned by planning. It may assign write scopes, but every durable product or repository behavior edit remains owned by `codex-implementation`.

Do not create a plan file unless the user requested a durable artifact, the repo already has a matching planning convention, or the work is actively multi-session. Otherwise provide the plan in the response.

For tiny edits or skill evaluations, an in-conversation checklist is enough unless the user asks for a durable plan file.

When a file is warranted, use `docs/plans/<short-name>.json` or an existing repo planning convention.

Minimal structure:

```json
{
  "objective": "",
  "non_goals": [],
  "constraints": [],
  "acceptance_criteria": [
    {
      "id": "AC1",
      "outcome": ""
    }
  ],
  "slices": [
    {
      "id": "S1",
      "title": "",
      "write_scope": [],
      "dependencies": [],
      "parallel": false,
      "acceptance_ids": ["AC1"],
      "evidence": [
        {
          "name": "focused-check",
          "acceptance_ids": ["AC1"],
          "method": ""
        }
      ],
      "risk": "",
      "status": "pending"
    }
  ],
  "final_verification": []
}
```

Do not over-plan small edits.
