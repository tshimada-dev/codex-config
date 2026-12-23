# Codex Config

[日本語](README.md) · [Working rules](AGENTS.md) · [Skills](skills/) · [Benchmarks](benchmarks/README.md)

I use these rules and skills to tell Codex how far a change should go, what to check, and where to pick up interrupted work. This repository contains my personal setup. Review the [global instructions](AGENTS.md) before adopting them across projects.

Suppose clearing a search form also resets the sort order. A request can be as short as this.

> Keep the selected sort order when I clear the filters. Preserve the default sort order on first load.

Codex traces the reset handler, reproduces the problem with a focused test when practical, and checks both behaviors after the fix. For a UI change, it also exercises the interaction in a browser and checks the final diff for unrelated edits.

## Preview and install

Use Git and PowerShell 7 or later on Windows, macOS, or Linux. Start with a full checkout.

```sh
git clone https://github.com/tshimada-dev/codex-config.git
cd codex-config
pwsh ./scripts/install.ps1 -WhatIf
```

The [installer](scripts/install.ps1) uses `CODEX_HOME` if set and `~/.codex` otherwise. The copy of `AGENTS.md` there applies across projects. To inspect the files in isolation, pass `-CodexHome` with a fresh directory. This changes only the install destination.

Once you have checked the preview, run the same command without `-WhatIf`.

```sh
pwsh ./scripts/install.ps1
```

The installer copies tracked files from `AGENTS.md`, `rules/`, `templates/`, and `skills/codex-*/`. It reads the working tree, so local edits to tracked files count. It skips identical files and stops at a conflict. Earlier changes remain in place if a later step fails.

Open a new chat in the target project and ask Codex to identify the active instructions and test commands without editing files.

### Updates and optional settings

After updating the checkout, preview the exact options you plan to use. Remove `-WhatIf` only after checking every replacement or deletion.

| Goal | Command |
| --- | --- |
| Replace differing files and keep backups | `pwsh ./scripts/install.ps1 -Overwrite -Backup -WhatIf` |
| Also remove previously managed files dropped in this update | `pwsh ./scripts/install.ps1 -Overwrite -Prune -Backup -WhatIf` |
| Include shared settings and profiles in the install | `pwsh ./scripts/install.ps1 -InstallConfig -Backup -WhatIf` |

The installer writes `.codex-config-managed-files` in the destination. Pruning compares the previous list with the current one. It can remove locally edited copies. An update without `-Prune` leaves retired files on disk and drops them from the new list. Backups go in a timestamped directory next to the installation.

`-InstallConfig` adds keys from [config.base.toml](config/config.base.toml) and copies the [profiles](config/profiles/). Existing settings and profiles have a separate replacement switch, `-OverwriteConfig`. Check the [configuration guide in Japanese](config/README.md) for conflict handling.

| Profile | Workspace access | Network | Typical use |
| --- | --- | --- | --- |
| `safe` | Read only | Off | Inspect an unfamiliar repository |
| `local-check` | Write | Off | Test with dependencies already installed |
| `workspace` | Write | On | Develop with network access |

Start with `codex --profile safe` for an unfamiliar repository. Build and test scripts can execute arbitrary code. Confirm trust through the runtime or the user before running them. The shared settings use `on-request` with `auto_review`. Automatic review of a command leaves the user's authorization limits in place.

## Choose the help you need

For a small, clear change, describe the expected behavior and the constraints. You can also name a skill explicitly, for example `$codex-repo-scout`.

| Situation | Skill |
| --- | --- |
| Ownership or test coverage is unclear | [Trace the relevant paths](skills/codex-repo-scout/SKILL.md) |
| Several changes must ship in order | [Plan the sequence](skills/codex-plan-slices/SKILL.md) |
| A failure is intermittent | [Reproduce it and test hypotheses](skills/codex-debug-discipline/SKILL.md) |
| The fix is understood | [Implement and check the change](skills/codex-implementation/SKILL.md) |
| A screen or interaction changed | [Check the UI in a browser](skills/codex-ui-quality-gate/SKILL.md) |
| A patch needs review or selected review comments need fixes | [Check the diff and evidence](skills/codex-pr-readiness/SKILL.md) |

The [development workflow](rules/development-workflow.md) covers conflicts between requirements and existing behavior. It also defines when a check can be reused and how to report `ready`, `conditionally-ready`, or `not-ready`. Put project-specific commands, review criteria, and exceptions in the project's own [AGENTS.md](templates/repo-agents.md).

For work likely to exceed 30 minutes, span repositories or subsystems, involve CI fixes, or need resumption, keep one [run note](templates/agent-run.md) per task. The [continuity guide](rules/long-running-workflow.md) explains where to save it and what to verify on resume.

## Try the Copilot adapter

The [experimental adapter](scripts/install-copilot-skills.ps1) copies the six skills above and their dependencies to `~/.copilot/skills`. It converts `codex-*` names to `copilot-*` and packages the shared workflow with skills that reference it. The [skill registry](config/development-skills.json) defines the defaults and dependencies.

```powershell
./scripts/install-copilot-skills.ps1 -WhatIf
./scripts/install-copilot-skills.ps1 -SkillName repo-scout,implementation -WhatIf
```

Choose one preview, then repeat it without `-WhatIf`. A partial update keeps previously managed paths unless you pass `-Prune`. With that flag, only the selected skills and their dependencies remain in scope. Use `-Overwrite -Backup` to replace differing copies with backups.

Copilot has its own permission model. The optional [guardrail installer](scripts/install-copilot-guardrails.ps1) adds user instructions. Use `-ApplyVSCodeSettings -Backup` to update terminal auto-approval settings too. It stops at JSONC comments unless you accept losing them with `-AllowJsoncRewrite`.

## Evidence and examples

The [debugging comparison](docs/evaluations/debug-discipline-ab.md) found equal scores on two tasks. In the [implementation comparison](docs/evaluations/implementation-loop-lightweight-ab.md), the faster variant differed by task. The [benchmark guide](benchmarks/README.md) describes how to calibrate new tasks.

For an example outside code changes, inspect the [effort estimator](skills/codex-effort-estimator/SKILL.md), its [synthetic Excel workbook](docs/samples/estimator-synthetic-sample.xlsx), and a [single-case comparison with an experienced estimator](docs/case-studies/estimator-vs-veteran.md). The workbook uses fictional data. The case study separates reproducible calculations from reported judgments.

## License

[MIT](LICENSE)
