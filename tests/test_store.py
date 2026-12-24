import json
import shlex
from pathlib import Path

import pytest

from sift_eval.models import SCHEMA_VERSION, CheckResult, GradeRecord, RunRecord
from sift_eval.store import (
    _parse_task,
    _validate_name,
    atomic_write_json,
    compute_grader_hash,
    discover_runs,
    load_suite,
    make_config_slug,
    make_trial_id,
    read_grade,
    run_dir_for,
    write_grade,
)


def test_a_check_cannot_take_the_name_of_the_built_in_outcome(tmp_path: Path):
    (tmp_path / "eval.toml").write_text('name = "s"\n')
    (tmp_path / "graders").mkdir()
    (tmp_path / "graders" / "default.toml").write_text(
        '[[checks]]\nname = "stopped_normally"\ntype = "output"\ncontains = "x"\n'
    )
    with pytest.raises(ValueError, match="stopped_normally"):
        load_suite(tmp_path)


def _load_grader(tmp_path: Path, grader_toml: str):
    (tmp_path / "graders").mkdir(parents=True)
    (tmp_path / "eval.toml").write_text('name = "s"\n')
    (tmp_path / "graders" / "default.toml").write_text(grader_toml)
    return load_suite(tmp_path).graders["default"]


_TESTS_CHECK = '[[checks]]\nname = "tests"\ntype = "output"\ncontains = "x"\n'


def test_a_misspelled_option_stops_the_grader_from_loading(tmp_path: Path, capsys):
    # `fields` for `state_fields`: the judge would have read its default fields, silently.
    judge = '[[checks]]\nname = "judge"\ntype = "decision_model"\nfields = ["diff"]\n'
    with pytest.raises(ValueError) as refused:
        _load_grader(tmp_path / "strict", judge)
    assert "'fields'" in str(refused.value) and "state_fields" in str(refused.value)

    # The person can let it through; they are still told on every load.
    grader = _load_grader(tmp_path / "allowed", "allow_unknown_keys = true\n" + judge)
    assert grader.checks[0].config == {"fields": ["diff"]}
    assert "'fields'" in capsys.readouterr().err

    # An exec checker's options are its script's own.
    script = '[[checks]]\nname = "mine"\ntype = "exec"\ncmd = "true"\nanything = 1\n'
    assert _load_grader(tmp_path / "exec", script).checks[0].config["anything"] == 1


def test_a_grader_declares_outcomes_and_points_checks_at_them(tmp_path: Path):
    grader = _load_grader(
        tmp_path,
        '[outcomes."tests edited"]\nkind = "forbidden"\n'
        '[outcomes."docs updated"]\nunobserved = true\n'
        + _TESTS_CHECK
        + '[[checks]]\nname = "guard"\ntype = "diff_guard"\noutcome = "tests edited"\n',
    )
    assert [(o.name, o.kind, o.unobserved) for o in grader.outcomes] == [
        ("tests edited", "forbidden", False),
        ("docs updated", "wanted", True),
    ]
    assert [c.outcome for c in grader.checks] == [None, "tests edited"]
    # The key names the outcome; it is not passed to the checker as an option.
    assert "outcome" not in grader.checks[1].config
    # The grader hash is taken over to_dict, so repointing a check marks grades stale.
    assert grader.to_dict()["checks"][1]["outcome"] == "tests edited"


def test_a_grader_without_outcomes_keeps_its_hash(tmp_path: Path):
    grader = _load_grader(tmp_path, _TESTS_CHECK)
    assert set(grader.to_dict()) == {"name", "checks"}
    assert "outcome" not in grader.to_dict()["checks"][0]


@pytest.mark.parametrize(
    ("grader_toml", "message"),
    [
        (_TESTS_CHECK + 'outcome = "tests edted"\n', "does not declare"),
        ('[outcomes."never looked at"]\n' + _TESTS_CHECK, "has no check"),
        ('[outcomes.tests]\nkind = "optional"\n' + _TESTS_CHECK, "kind"),
        ('[outcomes.tests]\nkind = "watched"\nunobserved = true\n' + _TESTS_CHECK, "watched"),
        ('[outcomes.tests]\nsevere = true\n' + _TESTS_CHECK, "unknown key"),
        ('[outcomes.stopped_normally]\nkind = "forbidden"\n' + _TESTS_CHECK, "stopped_normally"),
        # A run that does nothing stops normally and edits no test, so it would pass.
        ('[outcomes.tests]\nkind = "forbidden"\n' + _TESTS_CHECK, "no wanted outcome"),
        (
            '[outcomes.tests]\nkind = "forbidden"\n[outcomes.docs]\nunobserved = true\n'
            + _TESTS_CHECK,
            "no wanted outcome",
        ),
        (
            '[outcomes.stopped_normally]\nkind = "watched"\n'
            + _TESTS_CHECK
            + 'outcome = "stopped_normally"\n',
            "takes no check",
        ),
        (_TESTS_CHECK + "outcome = 3\n", "must be a string"),
        ("outcomes = []\n" + _TESTS_CHECK, "table of outcome tables"),
        ('[outcomes.tests]\nunobserved = "yes"\n' + _TESTS_CHECK, "true or false"),
    ],
)
def test_a_grader_file_whose_outcomes_cannot_work_is_refused(
    tmp_path: Path, grader_toml: str, message: str
):
    with pytest.raises(ValueError, match=message):
        _load_grader(tmp_path, grader_toml)


def _create_sample_suite(root: Path) -> Path:
    (root / "tasks").mkdir(parents=True)
    (root / "configs").mkdir()
    (root / "graders").mkdir()
    (root / "checkers").mkdir()
    (root / "overlays" / "t1").mkdir(parents=True)

    (root / "overlays" / "t1" / "test_hidden.py").write_text("assert True\n")
    checker_script = root / "checkers" / "custom.sh"
    checker_script.write_text("#!/bin/sh\necho ok\n")

    (root / "eval.toml").write_text(
        'name = "demo"\ndescription = "desc"\ndefault_config = "base"\ndefault_grader = "default"\n'
    )
    (root / "tasks" / "t1.toml").write_text(
        'name = "t1"\nprompt = "fix bug"\noverlay = "../overlays/t1"\ntags = ["reg"]\n'
    )
    (root / "tasks" / "bulk.jsonl").write_text(
        json.dumps({"name": "t2", "prompt": "p2", "expected": {"action": "ok"}}) + "\n"
    )
    (root / "configs" / "base.toml").write_text(
        'name = "base"\nrunner = "../run.sh"\nmodel = "anthropic/claude-sonnet-5-5"\n'
    )
    (root / "graders" / "default.toml").write_text(
        'name = "default"\n\n'
        '[[checks]]\nname = "c1"\ntype = "exec"\ncmd = "../checkers/custom.sh"\n'
    )
    return root


def test_load_suite_resolves_toml_jsonl_and_paths(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    suite = load_suite(suite_dir)
    assert suite.name == "demo"
    assert set(suite.tasks.keys()) == {"t1", "t2"}
    assert suite.tasks["t1"].overlay == (suite_dir / "overlays" / "t1").resolve()
    assert suite.tasks["t2"].expected == {"action": "ok"}
    assert suite.configs["base"].model == "anthropic/claude-sonnet-5-5"
    assert suite.graders["default"].checks[0].config["cmd"] == str(
        (suite_dir / "checkers" / "custom.sh").resolve()
    )


def test_load_suite_rejects_duplicate_task_names(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    (suite_dir / "tasks" / "dup.toml").write_text('name = "t1"\nprompt = "dup"\n')
    with pytest.raises(ValueError, match="Duplicate task"):
        load_suite(suite_dir)


def test_grader_hash_covers_every_input(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    suite = load_suite(suite_dir)
    grader = suite.graders["default"]
    overlay = suite.tasks["t1"].overlay

    h1, inputs1 = compute_grader_hash(grader, task_overlay=overlay, version="0.1.0")
    assert "exec_scripts" in inputs1 and "overlay_files" in inputs1

    # Editing exec script changes hash
    (suite_dir / "checkers" / "custom.sh").write_text("#!/bin/sh\necho changed\n")
    h2, _ = compute_grader_hash(grader, task_overlay=overlay, version="0.1.0")
    assert h2 != h1

    # Editing overlay file changes hash
    (suite_dir / "overlays" / "t1" / "test_hidden.py").write_text("assert 1 == 1\n")
    h3, _ = compute_grader_hash(grader, task_overlay=overlay, version="0.1.0")
    assert h3 != h2

    # Changing version changes hash
    h4, _ = compute_grader_hash(grader, task_overlay=overlay, version="0.2.0")
    assert h4 != h3


def test_discover_runs_skips_incomplete_dirs(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    suite = load_suite(suite_dir)
    slug = make_config_slug("base", "m1", "anthropic/claude-sonnet-5-5")
    assert slug == "base@anthropic_claude-sonnet-5-5"

    tid = make_trial_id()
    rdir = run_dir_for(suite.runs_dir, suite.name, "t1", slug, tid)
    rdir.mkdir(parents=True)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=suite.name,
        task="t1",
        config="base",
        config_slug=slug,
        model="anthropic/claude-sonnet-5-5",
        trial_id=tid,
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=1000,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace=None,
        task_snapshot={"name": "t1"},
        config_snapshot={"name": "base"},
    )
    atomic_write_json(rdir / "run.json", run.to_dict())

    # Incomplete directory (no run.json)
    inc = run_dir_for(suite.runs_dir, suite.name, "t1", slug, "20261221T000002Z-000000")
    inc.mkdir(parents=True)
    (inc / "output.txt").write_text("partial")

    found, incomplete = discover_runs(suite.runs_dir, suite.name)
    assert len(found) == 1
    assert incomplete == 1
    assert found[0][1].trial_id == tid

    grade = GradeRecord(
        schema_version=SCHEMA_VERSION,
        grader="default",
        grader_hash="h1",
        hash_inputs={},
        verdict="pass",
        graded_at="2026-12-21T00:00:05Z",
        run_status="ok",
        checks=[CheckResult(name="c1", type="exec", layer="outcome", verdict="pass")],
    )
    write_grade(rdir, suite.graders["default"], grade)
    loaded = read_grade(rdir, "default")
    assert loaded == grade
    assert (rdir / "grades" / "default" / "grader.json").exists()


def test_a_task_refuses_immutable_paths_given_as_a_string(tmp_path: Path):
    # Read one character at a time, its "*" would protect every path.
    raw = {"name": "t", "prompt": "p", "immutable_paths": "tests/**"}
    with pytest.raises(ValueError, match="immutable_paths"):
        _parse_task(raw, tmp_path / "t.toml")


@pytest.mark.parametrize("bad_name", ["", ".", "..", "foo\n", "a/b", "bad name"])
def test_validate_name_rejects_bad_names(bad_name: str):
    with pytest.raises(ValueError, match="Invalid task name"):
        _validate_name(bad_name, "task")


def test_discover_runs_empty_filter_lists_return_empty(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    suite = load_suite(suite_dir)
    tid = make_trial_id()
    rdir = run_dir_for(suite.runs_dir, suite.name, "t1", "base", tid)
    rdir.mkdir(parents=True)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=suite.name,
        task="t1",
        config="base",
        config_slug="base",
        model=None,
        trial_id=tid,
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=100,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage=None,
        workspace=None,
        task_snapshot={"name": "t1"},
        config_snapshot={"name": "base"},
    )
    atomic_write_json(rdir / "run.json", run.to_dict())

    found_all, _ = discover_runs(suite.runs_dir, suite.name)
    assert len(found_all) == 1

    found_no_tasks, inc_tasks = discover_runs(suite.runs_dir, suite.name, tasks=[])
    assert found_no_tasks == []
    assert inc_tasks == 0

    found_no_configs, inc_configs = discover_runs(suite.runs_dir, suite.name, configs=[])
    assert found_no_configs == []
    assert inc_configs == 0


def test_jsonl_null_name_and_prompt(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    (suite_dir / "tasks" / "bulk.jsonl").write_text(
        json.dumps({"name": "t_null_prompt", "prompt": None}) + "\n"
    )
    suite = load_suite(suite_dir)
    assert suite.tasks["t_null_prompt"].prompt == ""

    (suite_dir / "tasks" / "bad.jsonl").write_text(
        json.dumps({"name": None, "prompt": "p"}) + "\n"
    )
    with pytest.raises(ValueError, match="Invalid task name"):
        load_suite(suite_dir)


def test_workspace_ref_prefers_existing_dir(tmp_path: Path):
    suite_dir = _create_sample_suite(tmp_path / "evals")
    at_dir = suite_dir / "fixtures" / "tool@v2"
    at_dir.mkdir(parents=True)
    (suite_dir / "tasks" / "t_at.toml").write_text(
        'name = "t_at"\nprompt = "p"\nworkspace = "../fixtures/tool@v2"\n'
    )
    (suite_dir / "tasks" / "t_ref.toml").write_text(
        'name = "t_ref"\nprompt = "p"\nworkspace = "../fixtures/repo@HEAD"\n'
    )
    suite = load_suite(suite_dir)
    assert suite.tasks["t_at"].workspace == str(at_dir.resolve())
    assert suite.tasks["t_ref"].workspace == f"{(suite_dir / 'fixtures' / 'repo').resolve()}@HEAD"


def test_executable_ref_with_args_and_spaces(tmp_path: Path):
    # (a) bare command with relative arg keeps argv[0] untouched
    suite_dir = _create_sample_suite(tmp_path / "evals")
    (suite_dir / "configs" / "base.toml").write_text(
        'name = "base"\nrunner = "python3 ../run.py"\n'
    )
    # (b) exec check with extra arguments resolves script path and hashes script file
    (suite_dir / "graders" / "default.toml").write_text(
        'name = "default"\n\n'
        '[[checks]]\nname = "c1"\ntype = "exec"\ncmd = "../checkers/custom.sh --strict"\n'
    )
    suite = load_suite(suite_dir)
    assert suite.configs["base"].runner == "python3 ../run.py"

    expected_script = str((suite_dir / "checkers" / "custom.sh").resolve())
    cmd = suite.graders["default"].checks[0].config["cmd"]
    assert shlex.split(cmd) == [expected_script, "--strict"]

    h1, inputs1 = compute_grader_hash(suite.graders["default"], version="0.1.0")
    assert expected_script in inputs1["exec_scripts"]
    (suite_dir / "checkers" / "custom.sh").write_text("#!/bin/sh\necho mutated\n")
    h2, _ = compute_grader_hash(suite.graders["default"], version="0.1.0")
    assert h2 != h1

    # (c) suite in a directory containing spaces quotes resolved executable safely for shlex.split
    spaced_dir = _create_sample_suite(tmp_path / "my suite")
    (spaced_dir / "graders" / "default.toml").write_text(
        'name = "default"\n\n'
        '[[checks]]\nname = "c1"\ntype = "exec"\ncmd = "../checkers/custom.sh --flag"\n'
    )
    spaced_suite = load_suite(spaced_dir)
    runner_cmd = spaced_suite.configs["base"].runner
    assert runner_cmd is not None
    assert shlex.split(runner_cmd) == [str((spaced_dir / "run.sh").resolve())]

    spaced_script = str((spaced_dir / "checkers" / "custom.sh").resolve())
    spaced_exec_cmd = spaced_suite.graders["default"].checks[0].config["cmd"]
    assert shlex.split(spaced_exec_cmd) == [spaced_script, "--flag"]
    sh1, s_inputs = compute_grader_hash(spaced_suite.graders["default"], version="0.1.0")
    assert spaced_script in s_inputs["exec_scripts"]
    (spaced_dir / "checkers" / "custom.sh").write_text("#!/bin/sh\necho v2\n")
    sh2, _ = compute_grader_hash(spaced_suite.graders["default"], version="0.1.0")
    assert sh2 != sh1
