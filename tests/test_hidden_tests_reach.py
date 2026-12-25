from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from small_eval import make_eval, save_trial

from sift_eval.cli import main
from sift_eval.grader import grade_suite
from sift_eval.runner import run_suite
from sift_eval.store import atomic_write_json, load_json, load_suite


def _trial(root: Path, number: int, *, status: str = "ok", **record: dict[str, str]) -> Path:
    trial = save_trial(root, f"20261225T10000{number}Z-aaa111", status=status)
    run = load_json(trial / "run.json")
    for snapshot, fields in record.items():
        run[snapshot].update(fields)
    atomic_write_json(trial / "run.json", run)
    return trial


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_eval(tmp_path / "orders")


HIDDEN = {"overlay": "/evals/hidden/t1"}
BOXED = {"sandbox": "docker.py"}


def _gate(root: Path, *flags: str) -> int:
    return main(["gate", str(root), "--max-infra-errors", "9", *flags])


def test_only_a_trial_that_could_open_its_hidden_tests_is_marked(root: Path, capsys) -> None:
    exposed = _trial(root, 1, task_snapshot=HIDDEN)
    kept = [
        _trial(root, 2),
        _trial(root, 3, task_snapshot=HIDDEN, config_snapshot=BOXED),
        # No agent ran in it.
        _trial(root, 4, task_snapshot=HIDDEN, status="infra_error"),
    ]
    grade_suite(load_suite(root))

    def shown(trial: Path) -> tuple[bool, bool]:
        assert main(["inspect", str(trial), "--json"]) == 0
        marked = json.loads(capsys.readouterr().out)["run"]["hidden_tests_in_reach"]
        assert main(["inspect", str(trial)]) == 0
        return marked, "Hidden tests:" in capsys.readouterr().out

    assert shown(exposed) == (True, True)
    assert [shown(trial) for trial in kept] == [(False, False)] * 3
    assert "hidden_tests_in_reach" not in load_json(exposed / "run.json")

    assert main(["report", str(root), "--json"]) == 0
    [config] = json.loads(capsys.readouterr().out)["configs"].values()
    assert config["hidden_tests_in_reach"] == 1
    assert main(["report", str(root)]) == 0
    assert "Note: 1 run(s) had no sandbox" in capsys.readouterr().out

    assert _gate(root) == 0
    capsys.readouterr()
    assert _gate(root, "--require-sandbox") == 1
    assert "1 trial(s) of tasks with hidden tests ran without a sandbox" in capsys.readouterr().err


def test_a_python_target_is_outside_the_sandbox_of_its_config(root: Path) -> None:
    (root / "hidden").mkdir()
    (root / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p"\noverlay = "../hidden"\n')
    (root / "box.py").write_text("raise SystemExit('never started')\n")
    (root / "configs" / "default.toml").write_text('name = "default"\nsandbox = "../box.py"\n')
    [(_, run)] = run_suite(root, n=1, target=lambda task, ctx: "ok").runs
    assert run.config_snapshot["sandbox"]
    assert (run.in_sandbox, run.hidden_tests_in_reach) == (False, True)


def test_a_runner_is_inside_the_sandbox_of_its_config(root: Path) -> None:
    (root / "hidden").mkdir()
    (root / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p"\noverlay = "../hidden"\n')
    # A wrapper that starts no box and prints what a runner would.
    wrapper = root / "box.py"
    wrapper.write_text(f"#!{sys.executable}\nprint('ok')\n")
    wrapper.chmod(0o755)
    (root / "configs" / "default.toml").write_text(
        'name = "default"\nsandbox = "../box.py"\nrunner = "echo"\n'
    )
    [(_, run)] = run_suite(root, n=1).runs
    assert (run.status, run.in_sandbox, run.hidden_tests_in_reach) == ("ok", True, False)


def test_the_gate_asks_for_no_sandbox_where_nothing_is_hidden(root: Path) -> None:
    _trial(root, 1)
    grade_suite(load_suite(root))
    assert _gate(root, "--require-sandbox") == 0
