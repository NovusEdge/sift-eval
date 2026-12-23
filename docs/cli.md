# CLI reference

Run `sift <command> --help` for every flag. `--runs-dir DIR` is accepted by every command that reads or writes trials.

| Command | Does |
|---|---|
| `sift init [dir] [--template coding-agent\|python-agent] [--force]` | Scaffold a suite |
| `sift run <suite> [-c CONFIG] [-t TASK] [-m MODEL] [-n N] [-j JOBS] [-g [GRADER]] [--json]` | Run trials until each task and config has `N`, optionally grading each one |
| `sift grade <suite> [-g GRADER] [-c CONFIG] [-t TASK] [--regrade] [--all-checks] [-j JOBS] [--json]` | Grade saved trials; `--regrade` replaces existing grades; `--all-checks` also runs judge checks on trials a required check already failed |
| `sift report <suite> [-g GRADER] [--by-task] [--k K] [--uncertain] [--disagreements] [--json\|--md]` | Pass rates, `pass@k` and `pass^k`, cost per successful task, p50/p95 duration, agreement with human reviews |
| `sift gate <suite> [--min-pass-rate R] [--min-trials N] [--baseline FILE] [--max-regression R] [--json] ...` | Exit 1 if a CI threshold is not met |
| `sift inspect <trial_dir> [--grader GRADER] [--json]` | Print one trial and its grades |
| `sift compare <suite> --config-a A --config-b B [--provider vertex\|ollama\|system_one] ...` | Pairwise A/B judging, run in both orders |
| `sift serve <suite> [--host HOST] [--port PORT] [-g GRADER]` | Local web UI for diffs, traces and human review |

With the `pretty` extra installed, the plain `report` tables, `gate` results, the grades in `inspect`, `--help`, and the progress bar and summary line of `run` are styled on a terminal. Piped, `--json` and `--md` output are unchanged.

## JSON output

`run`, `grade`, `report`, `gate`, `inspect` and `compare` take `--json` and print one JSON object on stdout. Exit codes are the same as without it. Warnings stay on stderr. When the command itself fails, for example on a missing suite, stdout is empty and the exit code is 1, so treat empty stdout as an error.

| Command | Keys |
|---|---|
| `run --json` | `executed`, `ok`, `agent_error`, `infra_error`, `graded`, and `trials`: a list of `dir`, `task`, `config`, `status` |
| `grade --json` | `graded`, `current`, `stale`, `infra_skipped`, and `grades`: a list of `dir`, `verdict` for every trial it looked at, including grades that were already current or stale. Trials counted in `infra_skipped` are not listed |
| `gate --json` | `passed`, `config`, `reasons`. Printed on stdout for a failure too; without `--json` a failure goes to stderr |
| `inspect --json` | `run` (the contents of `run.json`), `trace` (every event, where the text form shows the first 30), `grades` keyed by grader |

A `dir` from `run --json` is the argument `inspect` takes:

```bash
sift run evals -n 3 -g --json | jq -r '.trials[] | select(.status != "ok") | .dir'
```

## Comparing grades with human reviews

When trials have reviews saved by `sift serve`, `sift report` adds a line that counts how they compare with the selected grader:

| Grade | Human reviews | Counted as |
|---|---|---|
| `pass`, `fail` or `uncertain` | All the same as the grade | agree |
| `pass` | All `fail` | disagree |
| `fail` | All `pass` | disagree |
| `uncertain` | All `pass` or all `fail` | undecided |
| `pass` or `fail` | All `uncertain` | undecided |
| `pass`, `fail` or `uncertain` | Reviewers gave different verdicts | split |
| `error` or none | Any | not compared |

`sift report --disagreements` lists the disagree, undecided and split trials with the review notes and the trial directory. Stale grades are compared too, and their rows are marked. Reviews do not change grades, pass rates or `sift gate`.

## What `sift gate` checks

`sift gate` checks one config; pass `-c` when the suite has more than one. It exits 0 only when all of these hold:

- Every task has at least `--min-trials` graded trials (default 1).
- No grade is `error`.
- Infra errors, uncertain grades, ungraded trials and stale grades are each within `--max-infra-errors`, `--allow-uncertain`, `--allow-ungraded` and `--allow-stale` (all default 0).
- The suite pass rate is at least `--min-pass-rate`, and `pass^k` at least `--min-pass-all-k`, when set.
- With `--baseline` (another config's name, or a saved `sift report --json` file), the pass rate has not dropped by more than `--max-regression` (default 0.05).
