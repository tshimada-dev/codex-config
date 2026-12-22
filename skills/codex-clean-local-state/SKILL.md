---
name: codex-clean-local-state
description: Diagnose and safely reduce oversized Codex desktop local state while preserving recent work. Use when the Codex app is slow, CODEX_HOME is unexpectedly large, logs_2.sqlite has many free pages, or the user wants to remove sessions older than a retention window. Supports guarded bulk session cleanup, metadata synchronization, SQLite compaction, Windows app-exit waiting, recoverable quarantine, backups, and post-restart verification.
---

# Clean Codex Local State

Use aggregate metadata only. Never read transcript contents, `auth.json`, secrets, config values, or log bodies.

## Safety contract

- Start read-only. Do not mutate local state until the user explicitly authorizes permanent deletion.
- Never delete all of `CODEX_HOME`. Keep config, auth, skills, plugins, attachments, worktrees, memories, goals, and unrelated application data out of scope.
- Fix one timezone-aware cutoff before shutdown. Do not let the retention window drift while waiting for the app to exit.
- Remove a thread only when both its transcript mtime and `threads.updated_at_ms` predate the cutoff.
- Protect the complete parent/child spawn component of any recent, missing, outside-root, unknown-timestamp, or job-referenced thread.
- Before filtering by project, protect every thread that shares a resolved rollout path and its entire spawn component. Recheck candidates under a database write lock after backup and stop before moving any transcript if the selection changed.
- Treat `agent_job_items` as an optional schema-generation table: when present, require `assigned_thread_id` and protect every referenced thread; when the table is wholly absent, record that reference source as unavailable and continue using the spawn graph. Never accept a present but incompatible table.
- Preserve transcript files without matching DB evidence.
- Require every execution candidate's ID, path, filesystem identity, size, file mtime, DB timestamp, and archive state to match the approved baseline. Abort if new or materially changed candidates appear.
- Identify the latest session for each normalized project working directory. If any execution candidate is the latest session for its project, disclose the project, thread ID, last update time, and size, then require explicit deletion approval that specifically includes those sessions before execution. General retention-cleanup approval given before this disclosure is insufficient.
- Stop Codex desktop processes before mutation. Never edit live SQLite state.
- Require every execution output directory to be a unique direct child of `CODEX_HOME/backups`.
- Validate all required state/log tables, columns, integrity, and foreign keys before creating the execution output or moving a transcript.
- Skip execution before creating the output directory when there are no transcript candidates and neither database has at least 64 MiB and 10% reclaimable free pages.
- Before creating backups, require enough free space for both database backups, the session index, twice the largest database as SQLite VACUUM workspace, plan metadata, and a 10% safety margin of that estimate with a 64 MiB minimum.
- Back up `state_5.sqlite`, `logs_2.sqlite`, and `session_index.jsonl` before mutation. Keep the backup until recent work has been opened successfully.
- Keep removed transcripts in the exact quarantine until post-restart verification passes. Purge them only as a separate explicitly approved operation.
- Prefer the official `codex delete` command for a small named set when the installed CLI supports it. Use the bundled bulk cleaner only for retention-based cleanup where the official CLI is unavailable or impractical.

## 1. Diagnose without changing state

Resolve `CODEX_HOME`; default to `~/.codex`. Run:

```powershell
python scripts/inspect_codex_state.py --root "$CodexHome" --days 14 --output "$AuditDir\inventory.json"
```

Report:

- total and old transcript counts/sizes for `sessions` and `archived_sessions`;
- `logs_2.sqlite` size and reclaimable free-page estimate;
- `state_5.sqlite` size;
- current Codex/ChatGPT process count and memory when process tools are available.

Do not infer that old transcript files alone are safe to delete.

## 2. Create the guarded baseline plan

Reuse the exact `cutoff` from `inventory.json`:

```powershell
python scripts/cleanup_stale_codex_sessions.py --root "$CodexHome" --cutoff "$Cutoff" --plan-output "$BaselinePlan"
```

Use a new plan path. At review time record the dry run's `baseline_sha256` separately with the cutoff, selected projects, candidates and approved latest IDs. Compare the reviewed file's SHA-256 with that recorded digest. Pass this exact value as `$BaselineSha256` to the waiter or executor. Never regenerate it from the file after approval. If the digest or proposed scope changes, stop and review a fresh plan with the user.

For a user-approved project-only cleanup, add one `--project-cwd <absolute-project-path>` argument per approved project. Confirm that `selection.project_cwds` contains only the normalized approved paths. Execution reloads this selection from the baseline and refuses a mismatch; never hand-edit candidates to create a subset.

Check that:

- `cross_boundary_edges` is zero;
- `latest_project_session_candidates` lists every candidate that is the latest session for its normalized project working directory;
- candidates have both old file and DB timestamps;
- recent or connected work is counted as protected;
- unmapped files are preserved;
- candidate count and bytes match what will be presented to the user.

Present the cutoff, permanent-deletion count, estimated transcript recovery, log compaction estimate, temporary backup/quarantine space, and the two-stage purge behavior. If `latest_project_session_candidates` is non-empty, also present each candidate's project, thread ID, last update time, and size, explicitly state that it is the last-used session for that project, and stop for deletion approval that specifically includes those sessions. Otherwise, if the user has not already authorized deletion, stop and ask for explicit approval.

If execution returns `status: no-op`, no output directory or backup was created. Report that retention cleanup is already in a steady state; do not force VACUUM or lower the safety thresholds merely to produce a change.

## 3. Execute only after app exit

Use a unique, nonexistent output directory under `CODEX_HOME/backups`. Use physical paths with no linked ancestors. For each explicitly approved latest session, add `--approve-latest-id <thread-id>` to the Python command. For the Windows waiter, add `'-ApprovedLatestIds', 'id1,id2'` to the argument list instead. Supply exactly the approved latest IDs, including ties. Omit the option when there are none. Never populate approvals automatically from a plan.

On Windows, launch the bundled waiter in a hidden PowerShell process so this Codex task can survive app shutdown:

```powershell
Start-Process -FilePath powershell.exe -WindowStyle Hidden -ArgumentList @(
  '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$SkillRoot\scripts\wait_and_execute.ps1`"",
  '-Execute', '-CodexHome', "`"$CodexHome`"", '-BaselinePlan', "`"$BaselinePlan`"",
  '-BaselineSha256', $BaselineSha256, '-OutputDir', "`"$OutputDir`"", '-Cutoff', "`"$Cutoff`""
)
```

Before quitting, give the user the exact status path (default `$BaselinePlan.status.txt`) and log path (default `$BaselinePlan.runner.log`). Both must be unused, distinct paths with unlinked parents. Ask them to quit Codex from the tray and read the latest status outside the app. The waiter ignores `ChatGPT Classic` but waits for the ChatGPT, codex, and codex-code-mode-host processes.

Reopen Codex and resume this task after `cleanup-succeeded` or `cleanup-skipped`. On `cleanup-failed` (including timeout or restart), confirm the waiter has exited and check whether mutation started before reopening. A missing or nonterminal status is inconclusive. Never restart while the cleaner might still be writing. A retry needs fresh status, log and execution output paths.

On non-Windows systems, do not use the PowerShell waiter. Arrange an equivalent external process that waits for all Codex desktop processes to exit, or have the user run the executor from a separate terminal after shutdown:

```text
python scripts/cleanup_stale_codex_sessions.py --root <CODEX_HOME> --cutoff <CUTOFF> --execute --ack-app-stopped --baseline <PLAN> --baseline-sha256 <APPROVED_SHA256> --output-dir <NEW_OUTPUT_DIR>
```

Do not pass `--ack-app-stopped` while the app is running.

## 4. Verify after restart

Run:

On resume, reuse the recorded `$OutputDir` exactly, including capitalization.

```powershell
python scripts/verify_cleanup.py --root "$CodexHome" --output-dir "$OutputDir"
```

Require all checks to pass:

- removed IDs exactly equal the execution candidates;
- no protected or recent rows/files are missing;
- no candidate files or index entries remain in their live locations;
- if the session index was backed up, the current index still exists and contains every protected ID from that backup;
- quarantine paths, device and file IDs, sizes, and nanosecond modification times match the execution plan, and directory IDs match the backup manifest;
- state, logs, and backup hash checks pass;
- SQLite foreign-key errors are zero in both state and logs;
- log row signature is unchanged across VACUUM; post-restart logs may only increase.

Report removed thread rows, quarantined transcript bytes, DB before/after sizes, backup path, and subjective process/memory improvement. Ask the user to open one or two recent work sessions before purging quarantine.

## 5. Purge quarantine only after successful verification

After `verification.json` reports `passed: true` and recent sessions open successfully, obtain separate explicit purge approval covering all latest sessions in the execution plan. Repeat `--approve-latest-id <thread-id>` for each of those IDs on the following command. Omit it only when there are none.

```powershell
python scripts/cleanup_stale_codex_sessions.py --root "$CodexHome" --purge-quarantine --ack-verified --output-dir "$OutputDir"
```

Verification marks its own previous report incomplete before checking. If it cannot update that report, stop and investigate. An older pass may still be visible. Before starting its journal, the purger independently repeats the live state and log database checks, protected file checks and index checks. A failed or unreadable check blocks deletion.

The purger also rechecks the backup directory, hashes and identities of both databases and the backed-up index (if present), the verification record and the entire quarantine. It checks file and ancestor identities again immediately before deletion. Transcript checks use only filesystem metadata. Keep other writers away. It rejects links, Windows reparse points, unexpected entries, mismatched plans or manifests, pre-existing `PURGED` markers and repeated purges. Keep older runs without identity records quarantined for investigation. Re-run verification after purge and retain the database/index backup until the user approves its removal separately.

## Failure handling

- If planning or preflight fails on required tables, columns, integrity, or foreign keys, stop. The only supported missing table is the explicitly optional `agent_job_items` table described above. Do not patch the DB ad hoc.
- If free-space preflight fails, report required and available bytes and stop before mutation. Do not bypass the check; free space must be created outside this skill's protected scope first.
- If the waiter reports failure, inspect its status, runner log, `FAILED.json`, backup, and quarantine. Do not start a second run with the same output directory.
- Before metadata commit, rollback attempts each transcript and the index independently. It leaves a file in quarantine if its identity or either parent chain changed or the live path has reappeared. Review any recovery failures in the current run's `FAILED.json` or stderr. Preserve both locations and obtain explicit approval before manual restoration.
- If failure occurs after metadata commit, preserve the backup and quarantine. Diagnose before retrying or restoring.
- If purge stops, preserve the output directory and all remaining files. The exclusive `purge-journal.jsonl` records the plan hash, IDs, per-file intent and confirmed deletions. Its presence blocks automatic retry. Verification reports current file states. Manually compare the `absent`, `retained` and `unresolved` IDs with the journal entries. A missing file alone does not prove deletion by the cleaner. In `recovery-required` mode, report differences and obtain a separate recovery decision. Never erase the journal or marker to force a retry. Database backups do not contain transcript bodies.
- If the app remains slow after successful cleanup, investigate renderer/process count, app caches, extensions/plugins, and current-version support separately; do not broaden deletion scope automatically.

## Bundled scripts

- `scripts/inspect_codex_state.py`: read-only aggregate inventory and reclaim estimate.
- `scripts/cleanup_stale_codex_sessions.py`: guarded plan, destructive executor, and exact verified purge.
- `scripts/wait_and_execute.ps1`: Windows app-exit waiter and executor launcher.
- `scripts/verify_cleanup.py`: backup-to-current post-restart audit and plan-linked verification artifact.
- `scripts/test_cleanup_stale_codex_sessions.py`: disposable integration tests for preflight, protection, rollback, quarantine, verification, and purge behavior.
- `scripts/test_wait_and_execute.ps1`: disposable Windows waiter checks.
