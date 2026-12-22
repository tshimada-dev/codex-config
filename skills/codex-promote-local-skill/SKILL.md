---
name: codex-promote-local-skill
description: Assess whether a local Codex Skill outside codex-config should be repository-managed, then safely promote, merge, or retain it. Use when Codex is asked to inspect newly added local Skills, judge repository-management value, harden or rename a Skill to the codex-* convention, add tests and Japanese references, commit it, install the committed version into CODEX_HOME, and remove the old Skill only after exact verification.
---

# Promote Local Skill

Evaluate local Skills consistently and make repository promotion recoverable and auditable.

## Shared development contract

Read and follow [`../../rules/development-workflow.md`](../../rules/development-workflow.md). Use `codex-repo-scout` for repository evidence, hand durable edits to `codex-implementation`, and use `codex-pr-readiness` for staging and commit readiness. Use `$skill-creator` when creating or substantially restructuring the promoted Skill.

## Authority modes

Classify the user's request before changing files:

- `assess`: inspect and report `promote`, `merge`, or `keep-local`; do not edit, commit, install, rename, or delete.
- `promote`: implement and commit the repository-managed Skill, but do not install or remove the local source unless requested.
- `full-migration`: assess, implement, commit, install from the commit, verify, and remove the old Skill when the user explicitly requested the complete workflow.

Do not infer permanent deletion authority from an assessment request.

## Safety invariants

- Treat the original local Skill as user-owned until final removal is verified and authorized.
- Never inspect or report the contents of `.env`, credentials, private keys, auth files (including backups), cookies, tokens, or other sensitive-looking files.
- Reject symbolic links, junctions, sensitive-looking files, and unexpected files instead of following, copying, or deleting them.
- Keep runtime noise such as `__pycache__`, `.pyc`, `.DS_Store`, and `Thumbs.db` out of the repository.
- Commit before installation. Install only tracked content from repository `HEAD`.
- Remove the old Skill last. Never remove it when the installed tree, managed manifest, commit, or original snapshot differs.
- Preserve unrelated dirty-worktree changes and unrelated Skills.

## 1. Snapshot the local source

Pass the original absolute paths for the repository, `CODEX_HOME`, source Skill, proposed repository Skill, and installed target. Reject symbolic links and junctions in path components before resolving them or descending into directories. Store the snapshot outside the source Skill and outside tracked repository paths.

```powershell
$Audit = "$RepoRoot/skills/codex-promote-local-skill/scripts/audit_skill_promotion.py"
if (-not [IO.Path]::IsPathFullyQualified($Audit) -or !(Test-Path -LiteralPath $Audit -PathType Leaf)) {
    throw "Expected an absolute audit script path in the trusted repository"
}
$ExpectedRoot = [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath($OldSkill))
```

In `assess` mode only, run this read-only inspection and go to step 2:

```powershell
$Report = python -B $Audit inspect --path "$OldSkill" | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $Report.root -ne $ExpectedRoot -or $Report.sensitive_paths.Count) {
    throw "Source inspection blocked"
}
```

For an authorized promotion, run `snapshot` directly with a fresh absolute output path. It checks the manifest and sensitive names before saving. If it reports a legacy one-path-per-line manifest, stop and review `scripts/install.ps1 -WhatIf` from a checkout **without the proposed Skill**. Complete the standard sync only when authorized, then restart at step 1. Never use a standard sync from the promotion commit to bypass review.

```powershell
$Snapshot = python -B $Audit snapshot --codex-home "$CodexHome" --path "$OldSkill" --output "$AuditSnapshot" | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $Snapshot.root -ne $ExpectedRoot -or
    $Snapshot.output -ne [IO.Path]::GetFullPath($AuditSnapshot) -or
    $Snapshot.sensitive_paths.Count -or $Snapshot.source_sha256 -notmatch '^[a-f0-9]{64}$') {
    throw "Source snapshot blocked"
}
$SourceDigest = $Snapshot.source_sha256
```

Keep the original absolute path and digest with the approval record. Never regenerate either to resume a migration. A changed source requires a fresh review and a new migration.

The snapshot records relative paths, sizes, and hashes for ordinary files. Record sensitive-looking paths by name only. Never open or hash them. Stop if the audit reports sensitive-looking paths or unsupported links. Do not silently exclude a real source file merely to make promotion pass.

## 2. Decide management value

Use `codex-repo-scout` to compare the local Skill with repository Skill descriptions, roles, dependencies, scripts, and tests.

Choose `promote` only when all applicable conditions hold:

- the workflow is reusable beyond one transient task;
- it does not depend on private data, secrets, or one machine's accidental state;
- repository maintenance, distribution, and version history add value;
- it has a distinct trigger and does not substantially duplicate an existing Skill;
- behavior can be validated with a deterministic test or a credible explicit check;
- its operational risk can be bounded by clear authority and failure rules.

Choose `merge` when an existing Skill owns the same trigger or workflow and can absorb the useful parts without becoming incoherent.

Choose `keep-local` when the Skill is personal, ephemeral, secret-bearing, machine-specific, too narrow to maintain, or not independently testable.

Report the decision and evidence. In `assess` mode, stop here.

## 3. Implement a promotion or merge

For promotion:

1. Select a concise `codex-*` name under 64 characters. Rename only when it improves convention, triggering, or collision avoidance.
2. Scaffold a new Skill with `$skill-creator`; do not move or mutate the original local directory.
3. Migrate only essential instructions, scripts, references, and assets. Replace absolute machine paths and personal assumptions with parameters or documented prerequisites.
4. Add or refresh `agents/openai.yaml`.
5. Add focused tests for scripts and fragile workflow rules.
6. Integrate the Skill into:
   - `config/development-skills.json`;
   - relevant `.github/workflows/validate.yml` checks;
   - `docs/ja/skills/<skill-name>.md`;
   - `docs/ja/README.md`.
7. Update Japanese source metadata with `scripts/check-ja-source-commits.ps1 -Update`.

For merge, edit the owning Skill through `codex-implementation`, add regression evidence, and do not create a redundant Skill directory.

## 4. Verify and commit before installation

Run the Skill validator:

```powershell
python "$SkillCreatorRoot/scripts/quick_validate.py" "$RepoRoot/skills/$SkillName"
```

Run focused tests first, followed by repository workflow validation, installer dry runs, Copilot packaging checks, and Japanese metadata checks when applicable.

Use `codex-pr-readiness` to review the scoped diff and stage only promotion files. Commit the coherent change before touching the installed target. Do not install from an uncommitted or partially staged Skill tree.

## 5. Install the committed Skill

Use the promotion installer below for this step. The general `install.ps1 -Overwrite` copies the worktree across managed paths and cannot enforce this approval. Run the trusted audit script from outside the installed target. Set `$ExpectedCommit` to the reviewed full commit ID from step 4 and keep it fixed through removal checks.

```powershell
$InstallArgs = @("--repo-root", $RepoRoot, "--skill-name", $SkillName,
                 "--codex-home", $CodexHome, "--expected-commit", $ExpectedCommit)
$SourceArgs = @("--old-skill-path", $OldSkill, "--source-snapshot", $AuditSnapshot,
                "--source-sha256", $SourceDigest)
python $Audit install @InstallArgs @SourceArgs
if ($LASTEXITCODE -ne 0) { throw "Promotion preview failed" }
```

Review the preview's exact destination, previous file inventory (or absence), additions and overwrites against user authority. Stop on any unexpected existing content or missing authority. The digest is a state check, not permission. Only after review, set `$ApprovedDigest` to that preview's `approval` value. Never pipe an unreviewed preview into apply or automatically refresh a stale digest.

```powershell
python $Audit install @InstallArgs @SourceArgs --apply $ApprovedDigest
if ($LASTEXITCODE -ne 0) { throw "Promotion install failed" }
```

Apply verifies the installation before returning. Use `python $Audit verify-install @InstallArgs` for a standalone check when resuming.

Apply shares `CODEX_HOME/.codex-config-install.lock` with the normal installer through verification. Stop on lock contention. It rechecks the source snapshot, previous target, manifest and pinned HEAD, then installs committed bytes with the repository's PowerShell CRLF policy and POSIX execute bits. It refuses to prune unexpected files. The manifest records this Skill's commit and snapshot digest under `skill_commits` and `skill_snapshots`, preserving global provenance. Report the retained backup path. If interrupted, preserve `CODEX_HOME/.promotion-*/previous` and `incoming`, inspect both trees and the manifest, and stop before removal.

If the local source already used the final Skill name, this is an in-place promotion. Do not perform a separate old-directory deletion.

## 6. Remove the old renamed Skill last

Proceed only in `full-migration` mode with explicit old-Skill removal authority. Verify that the old source is unchanged since assessment and that the installed target exactly matches the committed Skill:

```powershell
python $Audit verify-removal @InstallArgs @SourceArgs
if ($LASTEXITCODE -ne 0) { throw "Old Skill removal is blocked" }
```

Require `ready_for_old_skill_removal: true` and explicit authorization to quarantine and remove the old Skill. Use only the guarded command. It rechecks the source after Git and target verification, moves the audited direct child of `CODEX_HOME/skills` into private quarantine, checks identity and content again, then removes only recorded entries. A failed quarantine check restores the original when safe. Stop on any mismatch or interruption and preserve any quarantine remainder.

```powershell
python $Audit remove-old @InstallArgs @SourceArgs --confirm-remove
if ($LASTEXITCODE -ne 0) { throw "Inspect the original and quarantine before proceeding" }
```

After removal:

- confirm the old directory is absent;
- confirm the repository contains no unexpected changes;
- report the commit, installed file count, removed old path, and any unrelated worktree state left untouched.

## Failure handling

- If the snapshot changes, stop and review the new source state before creating a replacement snapshot.
- If promotion value is uncertain, prefer `keep-local` or `merge`; do not create a repository Skill merely to mirror every local directory.
- If tests or repository validation fail, do not commit or install.
- If installation differs from the committed tree or manifest, preserve both Skills and diagnose.
- If removal verification fails, preserve the old Skill and do not broaden the deletion scope.

## Bundled script

- `scripts/audit_skill_promotion.py`: source snapshots, guarded single-Skill installation from Git, verification, and old-Skill removal readiness.
- `scripts/test_audit_skill_promotion.py`: disposable regression tests for sensitive paths, runtime noise, tree mismatches, manifest coverage, and source preservation.
