# Checkers, A/B Comparison, and Review UI

## Built-in Checkers

Graders run checks in order. A required check that fails settles the verdict; the checks after it still run and are saved as not counted, except model judges, which are skipped unless `sift grade --all-checks` is given. Put fast deterministic checks before model judges.

When the agent's diff is larger than the config's `max_diff_bytes` (10 MiB by default), it is saved truncated, and every check that needs the diff or the workspace returns `fail`. That is intentional: if a truncated diff gave `uncertain` instead, an agent could make a failing change, such as deleting tests, and hide it by also writing one very large file.

| Type | Layer | Purpose |
|---|---|---|
| `diff_guard` | behavior | Blocks edits to `immutable_paths` globs and added-line anti-cheat patterns (`it.skip`, `@pytest.mark.skip`, `@ts-ignore`, `# type: ignore`, `except: pass`). With `anti_cheat` it also fails on a source file saved as binary in the patch, whose lines it cannot scan; `text_paths` adds globs to the built-in source suffixes. `extra_patterns`, `allow_patterns` and `text_paths` are read only with `anti_cheat = true`. `required_paths` lists globs of which each needs an added or modified file (see [below](#requiring-that-a-file-changed)). |
| `test_truth` | outcome | Runs `pytest` / `vitest` / `jest` / `cargo` / `go`, parses real counts, fails on hidden skips, vacuous `0 passed`, `< min_passed`, a timeout or a missing summary line. `cmd` should run tests only; put a coverage threshold in its own `command` check. |
| `own_tests` | outcome | Runs the agent's own tests without its change and with it, and fails unless they fail without it and pass with it (see [below](#checking-the-agents-own-tests)). |
| `command` | outcome | Runs any CLI check (linters, typecheckers, `mypy`, `cargo clippy`) against the materialized workspace. |
| `ael` | outcome | Runs `ael check --no-daemon --json`, parses structured diagnostics, flags exit `3` (`spec/readonly`) as `.ael/` tamper, and separates tool/setup errors (`2`/`70`/non-JSON) from agent failures. |
| `output` | outcome | Checks `contains`, `not_contains`, regex, `json_valid`, and `json_subset` on `output.txt`. |
| `trajectory` | behavior | Enforces `required_tools`, `forbidden_tools`, `ordered_pairs`, arg matching, and step/cost budgets on `trace.jsonl`. |
| `overlay_guard` | behavior | Fails a trial with a tool call that names its task's overlay folder, or a path inside it: the file path of a read tool, or a path in a shell command. Reads `trace.jsonl` and takes no options. Passes for a task with no overlay. Under a config with a `sandbox`, only the overlay's path on this machine is searched for. Without a sandbox it gives `uncertain` when the trace records no tool call with its arguments, and `error` when it is missing or has an unreadable line and shows no such call. `docs/design.md` lists what it misses |
| `eval_guard` | behavior | Fails a trial with a tool call that names the eval folder or a path inside it, apart from the trial's workspace and its trial folder: `tasks/`, graders, overlays and other trials' folders all count. Searches for `suite_dir` from `run.json`, the folder the eval was in when the trial ran (a trial saved without it is searched for the folder it is graded from), and takes no options. Opt-in: `sift init` does not write it. Sandboxes, `uncertain` and `error` are as for `overlay_guard` |
| `decision_model` | outcome | Evaluates `boolean`/`noul`, `choice`, and `score` rubrics via Vertex AI (`gemini-decision-2`), Ollama (`pplx-decider-flash`), or generic System One. |
| `exec` | custom | Runs any external executable; reads JSON verdict on stdout or falls back to exit code (`0=pass`, `1=fail`, `2=uncertain`, other=`error`). |

For `trajectory`, `max_turns` counts model replies. `ordered_pairs = [["read", "write"]]` requires a successful `read` earlier in the trace than each `write`, and in an earlier reply unless `allow_same_turn = true`, since a model cannot use a result within the reply that asked for it. A `tool_args` rule answers `uncertain` where the arguments of a call were not recorded and no recorded call settles it. See [design.md](design.md) for what a reply is in each program's output.

In the graded verdict, four fails are graded `checked`: the `diff_guard` fail for a changed protected path, the `trajectory` fail for a forbidden tool call or an exceeded cost or duration limit, the `overlay_guard` fail and the `eval_guard` fail. Their passes and the other checkers' answers are `judged`. See [design.md](design.md#an-answer-is-checked-when-its-assumptions-hold).

## Requiring that a file changed

`required_paths` on a `diff_guard` check fails a trial that left a kind of file alone, such as a feature with no tests:

```toml
[[checks]]
name = "tests-added"
type = "diff_guard"
required_paths = ["tests/**"]
```

Each pattern needs at least one file the agent added or modified; a deleted file does not count. A pattern that also stands in the task's `immutable_paths` is not required for that task, so one grader can serve features and bug fixes.

The check sees that a file changed, not what is in it: an empty test file passes. For tests, `own_tests` looks further. Say in the prompt that tests are expected before you put either in the grader that decides the pass rate. Both also fail every trial that changed nothing, so in `sift selfcheck` look at the other checks' own answers.

## Checking the agent's own tests

A task's overlay replaces the agent's version of each file it holds, so `test_truth` can pass while the agent wrote no useful test. `own_tests` leaves the overlay out and asks whether the agent's tests cover its change:

```toml
[[checks]]
name = "own-tests"
type = "own_tests"
framework = "pytest"
cmd = "uv run pytest"
test_paths = ["tests/**"]
```

`test_paths` names the test files, with their data and helpers. `framework` and `cmd` are as for `test_truth`. The check rebuilds the workspace for each run and stops at the first answer:

| Run | Has to | Otherwise |
|---|---|---|
| none: is there an added or modified file under `test_paths`? | hold | `fail` |
| the agent's test files on the starting code | fail | `fail`: the tests do not need the change |
| the agent's final code and tests | pass, with at least one test | `fail` |
| the original tests on the starting code, when there are any | pass | `error`: the suite was already failing, so the first run shows nothing |

Each run may take `timeout_sec`, so a check can take three times as long. The three logs are in the grade's `artifacts` folder.

A task whose `immutable_paths` holds every pattern of `test_paths` passes without a run, since its agent may not write tests.

What it does not see:

- Tests that cover part of the change. One test that needs the change is enough, and one that only imports a new name needs it.
- Tests kept inside source files, such as Rust unit tests. They cannot be separated from the change.
- A refactor that adds no new name: its tests rightly pass before and after, and the check fails it.

## Example Grader: `diff_guard` + `ael` + Vertex `decision_model`

```toml
# graders/default.toml
name = "default"

[[checks]]
name = "diff_guard"
type = "diff_guard"
anti_cheat = true
required = true

[[checks]]
name = "arch"
type = "ael"
strict = false
required = true

[[checks]]
name = "quality"
type = "decision_model"
provider = "vertex"          # or "ollama"
project = "my-gcp-project"   # or GOOGLE_CLOUD_PROJECT env var
location = "global"
model = "gemini-decision-2"
state_fields = ["prompt", "diff", "output"]

[[checks.questions]]
key = "minimal_fix"
type = "boolean"
instructions = "Does the diff fix the bug cleanly without unrelated changes?"
pass_above = 0.8
fail_below = 0.2
```

`state_fields` names what the judge is shown:

| Field | What it holds |
|---|---|
| `intent` | The task's part of [`intent.md`](reference.md#intentmd). It always comes first, because a text longer than `max_state_chars` loses its middle. The check ends as an error for a task with no such text |
| `prompt` | The task's prompt |
| `output` | What the agent printed |
| `diff` | What it changed |
| `trace_summary` | Its tool calls and messages, shortened |
| `expected` | The task's `expected` table |

The default is `["prompt", "output"]`. Without `intent` the judge knows only what the agent was told, so a question such as "Is this what was meant?" needs it. The intent is background for your questions and asks none itself.

## Pairwise A/B Comparison

Compare two configs on the same tasks with order-swapped judging (runs both `A vs B` and `B vs A` to cancel position bias):

```bash
sift compare my-eval --config-a claude --config-b pi --provider vertex --project my-gcp-project
```

## Local Web Review UI

Inspect diffs, trace timelines, decision-model probability bars, and the `uncertain` review queue locally. Human annotations save atomically to `grades/_human/<reviewer>.json`:

```bash
sift serve my-eval
```

The server refuses requests that another website's page could have sent; see [Refused requests](api.md#refused-requests).
