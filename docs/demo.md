# Demo eval

`scripts/make_demo_eval.py` writes a synthetic eval for demos and screenshots. Every trial, grade, proposal and review in it is made up: no model is called and no agent runs. `sift serve`, `sift report` and the MCP tools read it like any other eval.

## Quickstart

From a checkout of sift:

```
uv run python scripts/make_demo_eval.py demo-eval
sift serve demo-eval
```

The folder must be new or empty. `--seed N` gives other data; the same seed gives the same files, apart from the paths of the folder itself.

## What it holds

| Part | Contents |
|---|---|
| Tasks | 12 on a fictional invoices API: 7 features, 3 bug fixes, 2 refactors |
| Configs | `demo-careful` (strong, costly), `demo-balanced`, `demo-fast` (never passes `rate-limit` or `fix-cache-race`), `demo-flaky` (inconsistent, some timeouts), `demo-cheap` (cheap, weak, a few trials with no verdict). Every one runs `demo-agent` |
| Batches | 5 over two weeks: 180 trials, 3 per task and config |
| Grader | `guard`, `tests`, `lint`, a `judge` and `no_network`, which never fails |
| Proposals | 4 accepted, one of them sent back once and one that puts back an earlier text, and 1 open |
| Rounds | The version store and change log under `.sift/versions`, with each trial graded under every version |
| Other | 3 known runs, person decisions in `decisions/`, 6 person reviews, and files no check reads (`pyproject.toml`, a CI workflow) for `list_unchecked` |

The eval's description, its configs and `runners/demo-agent.py` all say the data is synthetic. `sift run` on it fails: the runner refuses to start.

## Limits

- Grades carry the hash of the sift that wrote them. After upgrading sift, generate the folder again, or every grade reads as stale.
- The tasks name no workspace, so `sift validate` warns, and a regrade or `sift rounds --judge` ends in errors. Read it; do not grade it.
- In `sift serve`, do not accept the open proposal or press a grade button: grading writes error grades into the demo, because it has no workspaces.
