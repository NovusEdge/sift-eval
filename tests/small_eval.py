"""An eval with one task, one config and one grader, and trials to go in it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sift_eval import proposals
from sift_eval.models import SCHEMA_VERSION, RunRecord
from sift_eval.store import atomic_write_json, load_suite, run_dir_for, write_trace_jsonl

GRADER = """name = "default"

[[checks]]
name = "says_ok"
type = "output"
contains = "ok"
"""


def make_eval(folder: Path, name: str = "orders", grader: str = GRADER) -> Path:
    for part in ("tasks", "configs", "graders"):
        (folder / part).mkdir(parents=True)
    (folder / "eval.toml").write_text(f'name = "{name}"\n', encoding="utf-8")
    (folder / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p1"\n', encoding="utf-8")
    (folder / "configs" / "default.toml").write_text('name = "default"\n', encoding="utf-8")
    # Written as given on Windows too, so that a test can compare the file with `grader`.
    (folder / "graders" / "default.toml").write_text(grader, encoding="utf-8", newline="\n")
    return folder


def accept_change(eval_dir: Path, new_text: str, title: str = "t") -> str:
    """The id of a proposal that an agent made and the person accepted."""
    suite = load_suite(eval_dir)
    now = (eval_dir / "graders" / "default.toml").read_bytes()
    proposal = proposals.propose_change(
        suite,
        grader="default",
        base_sha256=proposals.grader_sha256(now),
        new_text=new_text,
        title=title,
        reason="r",
        agent="codex",
    )
    proposals.accept(suite, proposal.id, digest=proposal.revisions[0].digest)
    return proposal.id


def save_trial(
    eval_dir: Path,
    trial_id: str,
    *,
    output: str = "ok",
    status: str = "ok",
    trace: list[dict[str, Any]] | None = None,
    diff: str = "",
) -> Path:
    """A trial started at the time in its id, such as `20261225T100000Z-aaa111`. Not graded."""
    suite = load_suite(eval_dir)
    trial_dir = run_dir_for(suite.runs_dir, suite.name, "t1", "default", trial_id)
    trial_dir.mkdir(parents=True)
    day, clock = trial_id[:8], trial_id[9:15]
    started_at = f"{day[:4]}-{day[4:6]}-{day[6:]}T{clock[:2]}:{clock[2:4]}:{clock[4:]}Z"
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=suite.name,
        task="t1",
        config="default",
        config_slug="default",
        model=None,
        trial_id=trial_id,
        started_at=started_at,
        finished_at=started_at,
        duration_ms=1000,
        status=status,
        exit_code=0 if status == "ok" else 1,
        timed_out=False,
        error=None,
        usage=None,
        workspace=None,
        task_snapshot={"name": "t1", "prompt": "p1"},
        config_snapshot={"name": "default"},
    )
    atomic_write_json(trial_dir / "run.json", run.to_dict())
    (trial_dir / "output.txt").write_text(output, encoding="utf-8")
    if trace is not None:
        write_trace_jsonl(trial_dir / "trace.jsonl", trace)
    if diff:
        # As sift writes it, on Windows too.
        (trial_dir / "diff.patch").write_text(diff, encoding="utf-8", newline="\n")
    return trial_dir
