# Repository Codex Instructions

## Project Shape

- Main source:
- Tests:
- Scripts:
- Docs:

## Working Rules

- Preserve unrelated user changes.
- Keep changes scoped to the requested behavior.
- Prefer repository-local helpers and conventions.
- Use subagents only for independently valuable bounded work, and follow the global Subagent Delegation rules for model choice, reasoning effort, context isolation, and parent ownership.
- Record long-running work at this repository's documented run-note location. If this repository has no convention, use `runs/<repo-name>/YYYYMMDD-HHMM-<short-task>.md` under `CODEX_HOME` (default `~/.codex`) instead of adding internal run notes to the repo.
- Add handoff notes to the active run note when one exists; use `docs/codex/handoffs/` only for standalone handoffs.

## Verification

- Format:
- Lint:
- Typecheck:
- Test:
- Build:
- CI parity: if any local command differs from CI, document the difference and do not silently treat it as equivalent.

## Safety

- Ask before destructive commands, remote mutations, deployments, migrations, publishing, or secret-handling operations.
- Do not inspect, print, copy, upload, or summarize secrets, tokens, private keys, cookies, or `.env` contents unless the user explicitly asks and the task requires it.
