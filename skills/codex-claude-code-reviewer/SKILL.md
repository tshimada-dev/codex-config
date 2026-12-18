---
name: codex-claude-code-reviewer
description: Use Claude Code as an external read-only reviewer only when the user explicitly requests Claude review or approves sending the selected work to Claude. A generic review or second-opinion request alone does not authorize sharing.
---

# Codex Claude Code Reviewer

Use this skill to ask Claude Code for a read-only review of Codex's work, then have Codex verify and act on the findings.

## Preconditions

- Use only when the user explicitly requested a Claude/Claude Code review or approved external model review.
- Confirm `claude` is available before attempting a review.
- Treat `claude -p` as an external call that may send repository context outside Codex and may incur Claude Code usage cost.
- Do not pass secrets, `.env` files, private keys, cookies, tokens, credential-like diffs, or sensitive customer data.
- Do not use this for production deployment, remote mutation, secret handling, or destructive operations.

## Workflow

1. Inspect the worktree yourself first:
   - Run `git status --short --branch`.
   - Identify changed files and unrelated user-owned changes.
   - Inspect the relevant diff enough to know what will be sent.

2. Choose the review scope:
   - Select only individually reviewed files. Check both staged and unstaged hunks, including context. If unrelated changes share a file, leave it out and review it locally.
   - The helper covers tracked changes only. A plan, branch, or PR requires separate scope selection. Never substitute an unrelated worktree diff.
   - For large diffs, split by subsystem and run focused reviews.
   - Review untracked files locally. Never stage files merely to include them in a review.

3. Prefer the helper script:
   - Use `scripts/invoke-claude-review.ps1` with `-Run` only after the external review is intentional.
   - Use `-ReviewPath` to select files. `-Scope` and `-ExtraPrompt` are outgoing text and do not restrict the diff.
   - Omit `-Run` to generate a local preview. Inspect the full prompt. The helper regenerates it on each run, so recheck if anything changes.

4. Triage Claude's output:
   - Verify each claimed issue against the repository.
   - Ignore speculative, style-only, or preference-only comments unless they matter to the user's request.
   - Fix confirmed issues yourself and preserve unrelated user changes.
   - Run the repository's real verification commands after any fix.
   - Report accepted findings, rejected findings, checks run, and residual risk.

## Helper Script

In PowerShell 7.3 or newer (`pwsh`), from the repository under review:

```powershell
$helper = "$HOME/.codex/skills/codex-claude-code-reviewer/scripts/invoke-claude-review.ps1"
$files = @('src/parser.ts', 'tests/parser.test.ts')
& $helper -ReviewPath $files -Scope 'Check regression risk'
# After inspecting the preview and confirming external review is authorized
& $helper -ReviewPath $files -Scope 'Check regression risk' -Run
```

Useful options:

- `-Scope "focus on API behavior and missing tests"` adds review focus.
- `-ExtraPrompt "The target branch is main"` adds safe context.
- `-ReviewPath` requires exact repository-relative paths with forward slashes. Directories and glob patterns are unsupported. Omitted paths, Git status, and untracked names are excluded from the prompt.
- `-RepoPath` locates the worktree. Relative `-OutFile` paths resolve at its root. A failed CLI call does not write a response.
- Preview saves the prompt in a temporary file without invoking Claude. `-Run` sends it from memory unless you also request a copy with `-KeepPrompt`.
- `-MaxBudgetUsd 1.00` changes the Claude Code budget cap.
- `-MaxPromptChars 200000` changes the prompt-size refusal threshold.

## Review Prompt Shape

Ask Claude for findings-first review output:

```text
Review the included Codex work as a senior code reviewer.
Do not modify files. Base your answer only on the provided context.
Prioritize correctness bugs, regressions, security/privacy issues, data loss, and missing tests.
Return findings first, ordered by severity, with file/path references when possible.
If there are no material issues, say so clearly and note residual risk.
```

## Guardrails

- Use the native Claude CLI. The helper starts in a temporary directory, disables built-in and MCP tools, suppresses hooks and skills, and disables session persistence. Do not relax these restrictions to work around a CLI failure.
- Do not outsource final judgment: Codex remains responsible for verification and implementation.
- Do not overwrite or stage unrelated user changes based on Claude's advice.
- The helper rejects sensitive-looking paths (including `.env*`, `.ssh/`, credential files and key material) and scans the whole prompt for common credential patterns. This check is heuristic. Exclude sensitive content and customer data manually, even when preview succeeds. On refusal, narrow the selection or review locally.
- If Claude Code is unavailable, say so and fall back to a normal Codex review.
