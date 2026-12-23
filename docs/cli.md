# CLI reference

Run `sift <command> --help` for every flag. `--runs-dir DIR` is accepted by every command that reads or writes trials.

| Command | Does |
|---|---|
| `sift init [dir] [--template coding-agent\|python-agent] [--force]` | Scaffold a suite |
| `sift run <suite> [-c CONFIG] [-t TASK] [-m MODEL] [-n N] [-j JOBS] [-g [GRADER]]` | Run trials until each task and config has `N`, optionally grading each one |
| `sift grade <suite> [-g GRADER] [-c CONFIG] [-t TASK] [--regrade] [-j JOBS]` | Grade saved trials; `--regrade` replaces existing grades |
| `sift report <suite> [-g GRADER] [--by-task] [--k K] [--uncertain] [--disagreements] [--json\|--md]` | Pass rates, `pass@k` and `pass^k`, cost per successful task, p50/p95 duration, agreement with human reviews |
| `sift gate <suite> [--min-pass-rate R] [--min-trials N] [--baseline FILE] [--max-regression R] ...` | Exit 1 if a CI threshold is not met |
| `sift inspect <trial_dir> [--grader GRADER]` | Print one trial and its grades |
| `sift compare <suite> --config-a A --config-b B [--provider vertex\|ollama\|system_one] ...` | Pairwise A/B judging, run in both orders |
| `sift serve <suite> [--host HOST] [--port PORT] [-g GRADER]` | Local web UI for diffs, traces and human review |

With the `pretty` extra installed, the plain `report` tables, `gate` results, the grades in `inspect`, `--help` and a progress bar during `run` are styled on a terminal. Piped, `--json` and `--md` output are unchanged.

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
