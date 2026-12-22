---
name: codex-claude-code-reviewer
description: Use Claude Code as an external read-only reviewer only when the user explicitly requests Claude review or approves sending the selected work to Claude. A generic review or second-opinion request alone does not authorize sharing.
---

# Codex Claude Code Reviewer

Use this skill to ask Claude Code for a read-only review of Codex's work, then have Codex verify and act on the findings.

## Preconditions

- Use only when the user explicitly requested a Claude/Claude Code review or approved external model review.
- For a live review, obtain the absolute native Claude path and its SHA-256 from a trusted installation record or verified release. Never trust a digest computed from an unverified candidate, a repository suggestion, or a PATH lookup. If either is unavailable, review locally.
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
   - Omit `-Run` to generate a local preview. Inspect the full file and retain its printed SHA-256. Pass that digest with `-ExpectedPromptSha256` only after confirming authorization to send the reviewed text.
   - If the regenerated prompt differs, the helper stops before launching Claude. Generate and inspect a fresh preview. Never automatically retry with a new hash.

4. Triage Claude's output:
   - Verify each claimed issue against the repository.
   - Ignore speculative, style-only, or preference-only comments unless they matter to the user's request.
   - Fix confirmed issues yourself and preserve unrelated user changes.
   - Run the repository's real verification commands after any fix.
   - Report accepted findings, rejected findings, checks run, and residual risk.

## Helper Script

In PowerShell 7.3 or newer (`pwsh`), from the repository under review:

```powershell
$codexRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { "$HOME/.codex" }
$helper = "$codexRoot/skills/codex-claude-code-reviewer/scripts/invoke-claude-review.ps1"
$files = @('src/parser.ts', 'tests/parser.test.ts')
& $helper -ReviewPath $files -Scope 'Check regression risk'
# Read the entire preview and confirm external review is authorized.
# Set $trustedPath and $trustedHash from the independently verified installation.
$cli = @{ ClaudeExecutable = $trustedPath; ExpectedClaudeSha256 = $trustedHash }
& $helper -ReviewPath $files -Scope 'Check regression risk' -Run @cli -ExpectedPromptSha256 '<preview SHA256>'
```

Useful options:

- `-Scope "focus on API behavior and missing tests"` adds review focus.
- `-ExtraPrompt "The target branch is main"` adds safe context.
- `-ReviewPath` requires exact repository-relative paths with forward slashes. Directories and glob patterns are unsupported. Omitted paths, Git status, and untracked names are excluded from the prompt.
- `-RepoPath` locates the worktree. Relative `-OutFile` paths resolve at its root. A failed CLI call does not write a response.
- Preview saves the exact UTF-8 input in a temporary file without invoking Claude. Its SHA-256 includes both diffs, scope, extra context and line endings. `-Run` sends the matching prompt from memory. Add `-KeepPrompt` to save a copy.
- `-ClaudeExecutable` must be a trusted, absolute local path to `claude.exe` on Windows or `claude` on Unix. For a symlinked installation use its verified direct target, such as `…/claude/versions/2.1.0` (with `.exe` on Windows). Keep the binary and its parent directories protected from untrusted writes. Links, aliases and script wrappers are refused. Re-verify `-ExpectedClaudeSha256` after updates. Both SHA-256 values are 64 hex digits.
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
