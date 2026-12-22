# Hypothesis Loop

Use the investigation state bundle as memory. Chat summaries and generated workbooks are secondary.

## Loop Shape

1. Review the full investigation bundle at start or resume. During uninterrupted work, read only the current hypothesis, relevant observations and changes since the last probe.
2. Identify the strongest plausible hypotheses supported by observations.
3. Choose one hypothesis to test next.
4. Define the smallest safe probe.
5. Run or ask the user to run the probe.
6. Append a raw-safe result summary to `command-log.jsonl`.
7. Update only records affected by the result.
8. Regenerate `workbook.xlsx` when spreadsheet review is useful.
9. Repeat.

When authorized and parent context is scarce, consider delegating step 5 and the first interpretation pass to a subagent. The parent still owns safety approval, final interpretation, and canonical state updates.

## Hypothesis Format

Write hypotheses like this:

```text
If <cause> is true, then <probe> will show <observable result>.
```

Good:

```text
If the device is not sending UDP packets to the server, then the server-side peer will continue to have no endpoint/latest handshake while the device-side wg transfer may show sent-only bytes.
```

Weak:

```text
Network problem.
```

## Subagent Prompts

When delegation is authorized, consider subagents when the investigation state has enough observations for independent review or when a specific hypothesis can be verified independently. Provide the bundle path or a compact export and a narrow task. Do not give them the desired conclusion.

Example prompt:

```text
Use the investigation state bundle at <path>. Review `STATE.md`, `checks.csv`, `command-log.jsonl`, `hypotheses.csv`, `timeline.csv`, and `connections.csv`. Identify assumptions that may be wrong, propose only falsifiable hypotheses supported by the observations, and recommend the next safest probes. Do not request destructive or production-mutating actions.
```

Hypothesis verification prompt:

```text
Use the investigation state bundle at <path>. Verify hypothesis <ID> only. Use read-only probes, local logs, or existing artifacts; do not mutate production, restart services, deploy, migrate, or handle secrets. Save large raw-safe outputs under `artifacts/` and write a compact evidence packet under `subagent-results/<ID>-<short-name>.md`. Recommend canonical state updates, but do not edit `STATE.md`, CSV, or JSONL files directly.
```

For multiple subagents, split by viewpoint:

- Network / routing reviewer
- Device-side reviewer
- Server / cloud-side reviewer
- Procedure / safety reviewer

Require each subagent to return:

- Assumptions challenged
- Hypotheses proposed or re-ranked
- Evidence used from the investigation state
- Next probes
- Safety concerns

For hypothesis verification tasks, require an evidence packet with:

- Hypothesis ID and exact hypothesis text
- Probe or analysis performed
- Safety class and confirmation that no mutation or secret handling occurred
- Observed result summary
- Evidence artifact paths
- Interpretation: `supported`, `weakened`, `disproved`, or `inconclusive`
- Recommended updates for `command-log.jsonl`, `checks.csv`, `hypotheses.csv`, `timeline.csv`, and `STATE.md`
- Open questions or blocked probes

## Updating After A Probe

Append the probe summary and update changed checks and hypotheses. Record material events in `timeline.csv`. Refresh `STATE.md` when the status or next action changes and check it before handoff.

When a subagent performed the probe, first review its evidence packet. Parent Codex decides whether to accept the interpretation and then applies accepted updates to the canonical files.

Do not leave important observations only in chat, only in a subagent result, or only in `workbook.xlsx`.
