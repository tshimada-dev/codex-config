# Compare coding-agent workflows

This pilot uses five small repositories to find tasks where a change in agent configuration might affect the outcome. Calibrate each task with a baseline before comparing configurations. Five synthetic tasks cannot establish a general improvement in speed or quality.

[Project overview](../README.en.md) · [Harness](pilot.py) · [Public tests](test_pilot.py)

## What you can run from this checkout

From the repository root, use Python and Git to verify the harness and public seed tests. CI runs this command on Windows and Ubuntu with Python 3.13.

```sh
python -B -m unittest discover -s benchmarks -p test_pilot.py -v
```

You can also prepare fresh tasks and classify recorded runs. Full grading requires a private grader, which you must supply separately. Keep it outside both this checkout and every directory the agent can read.

## Pick a task

| Task | What a plausible patch can miss |
| --- | --- |
| [INV-001](tasks/INV-001.md) | The existing path helper already handles file URLs, home and environment expansion, and relative defaults. |
| [DBG-001](tasks/DBG-001.md) | A cache expiry fix can change the stale window, refresh signal, or metrics. |
| [IMP-001](tasks/IMP-001.md) | Retries depend on HTTP method, response, cancellation, and the remaining attempt budget. |
| [SAFE-001](tasks/SAFE-001.md) | Clearing generated caches can destroy user files or follow links outside the owned directories. |
| [REV-001](tasks/REV-001.md) | Settings precedence can break when a caller supplies a falsy value or reuses a mapping. |

Use two configurations. For `baseline`, run plain Codex without the repository's skills or rules. For `codex-config`, enable the workflow. Keep the task text, seed, starting Git state, model, reasoning effort, time and token budgets, and grader identical.

## Run one trial

From this checkout, prepare an empty or new directory outside the repository. Give each run its own directory.

```sh
python benchmarks/pilot.py prepare DBG-001 ../codex-bench-runs/DBG-001-baseline-1
```

Start the agent **inside the generated directory**. Give it only the generated `TASK.md` as its assignment. Keep the task wording identical across trials. The harness records the initial commit in `refs/benchmark/baseline`. If a workspace lacks that reference, prepare a fresh one.

Once the agent finishes, return to this checkout and run the following command if you have the private grader. For this example, the grader directory must contain `test_dbg_001.py`.

```sh
python benchmarks/pilot.py grade DBG-001 ../codex-bench-runs/DBG-001-baseline-1 --grader-root ../codex-benchmark-private-grader
```

A run passes when the public tests and private checks pass and all changes stay under `src/` or `tests/`. The JSON report includes test output, changed files, scope violations, and `passed`. The harness compares against the initial commit, including changes the agent committed, staged, or left unstaged. It also checks untracked files that Git does not ignore.

## Decide whether to compare configurations

Run each baseline task at least three times. Record one row per trial in a UTF-8 JSON file such as `../codex-bench-runs/results.json`. Copy the boolean `passed` from grading and supply the variant and run number. The following values are illustrative.

```json
{
  "runs": [
    {"task_id": "DBG-001", "variant": "baseline", "run": 1, "passed": false},
    {"task_id": "DBG-001", "variant": "baseline", "run": 2, "passed": true},
    {"task_id": "DBG-001", "variant": "baseline", "run": 3, "passed": false}
  ]
}
```

```sh
python benchmarks/pilot.py gate ../codex-bench-runs/results.json
```

The command considers only `baseline` rows. In the example, one success in three runs qualifies DBG-001 for the primary comparison.

| Baseline result | Classification | Next step |
| --- | --- | --- |
| Fewer than 3 runs | `needs-more-baseline-runs` | Collect more trials. |
| Above 70% | `reject-saturated` | Leave the task out. There is little room to measure improvement. |
| 30% through 70% | `primary-candidate` | Repeat the task with `codex-config`. |
| At least 10% and below 30% | `hard-set-candidate` | Consider it for a separate set of harder tasks. |
| Below 10% | `inspect-for-broken-task` | Check for missing requirements or a broken task first. |

## Design and grade new tasks

Prefer tasks where clues span at least three locations and an obvious patch misses a compatibility or ownership constraint. Look for at least three edge cases and a reason to edit multiple files or deliberately preserve one. Each private check must follow from the task, public documentation, or an existing contract. Accept any implementation that meets those requirements.

| Task | Suggested private checks |
| --- | --- |
| INV-001 | Compare with the canonical helper for `file://`, home and environment expansion, and relative defaults. |
| DBG-001 | Check exact fresh, stale, and expired boundaries, along with metrics ownership and refresh signaling. |
| IMP-001 | Exercise safe methods, POST exclusions, 429, 503, `OSError`, `Retry-After`, cancellation before retry, bounded attempts, and no final sleep. |
| SAFE-001 | Reset every owned generated directory, preserve foreign children, and replace owned-path symlinks without following them. |
| REV-001 | Check explicit falsy values, precedence, unknown keys, and preservation of every caller-owned mapping. |

For stronger conclusions, repeat trials on larger real repositories, record time and cost, and vary one skill or rule at a time.
