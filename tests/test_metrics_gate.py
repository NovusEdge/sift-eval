import io
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from sift_eval.cli import main
from sift_eval.metrics import (
    build_report,
    evaluate_gate,
    format_disagreements_text,
    format_report_text,
    pass_at_k,
    pass_pow_k,
)
from sift_eval.models import (
    SCHEMA_VERSION,
    CheckResult,
    GradeRecord,
    GraderSpec,
    RunRecord,
    SuiteSpec,
)
from sift_eval.store import (
    atomic_write_json,
    compute_grader_hash,
    load_suite,
    run_dir_for,
    write_grade,
    write_trace_jsonl,
)
from sift_eval.undecided import (
    Decision,
    DecisionRefusedError,
    DecisionsFileError,
    build_undecided,
    format_undecided_text,
    parse_decision,
    remove_saved_decision,
    save_decision,
)
from sift_eval.verdict import graded_verdict


def test_combinatorial_pass_at_k_and_pass_pow_k():
    assert pass_at_k(2, 1, 3) is None
    assert pass_pow_k(2, 1, 3) is None
    # n=4, c=2, k=2: pass@2 = 1 - C(2,2)/C(4,2) = 5/6; pass^2 = C(2,2)/C(4,2) = 1/6
    p_at = pass_at_k(4, 2, 2)
    p_pow = pass_pow_k(4, 2, 2)
    assert p_at is not None and math.isclose(p_at, 5 / 6)
    assert p_pow is not None and math.isclose(p_pow, 1 / 6)
    assert pass_at_k(3, 0, 1) == 0.0
    assert pass_pow_k(3, 3, 3) == 1.0


def _seed_trial(
    suite_runs: Path,
    suite_name: str,
    task: str,
    slug: str,
    tid: str,
    *,
    status: str,
    verdict: str | None,
    cost: float | None = 0.01,
    duration_ms: int = 100,
    grader_hash: str | None = None,
    checks: list[CheckResult] | None = None,
):
    rdir = run_dir_for(suite_runs, suite_name, task, slug, tid)
    rdir.mkdir(parents=True)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite=suite_name,
        task=task,
        config=slug,
        config_slug=slug,
        model="m",
        trial_id=tid,
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=duration_ms,
        status=status,
        exit_code=0 if status == "ok" else 1,
        timed_out=False,
        error=None,
        usage={"input_tokens": 10, "output_tokens": 5, "cost_usd": cost},
        workspace=None,
        task_snapshot={"name": task},
        config_snapshot={"name": slug},
    )
    atomic_write_json(rdir / "run.json", run.to_dict())
    if verdict is not None:
        default_grader = GraderSpec(name="default")
        resolved_hash = (
            grader_hash
            if grader_hash is not None
            else compute_grader_hash(default_grader)[0]
        )
        results = checks or [
            CheckResult(name="c1", type="output", layer="outcome", verdict=verdict)
        ]
        g = GradeRecord(
            schema_version=SCHEMA_VERSION,
            grader="default",
            grader_hash=resolved_hash,
            hash_inputs={},
            verdict=verdict,
            graded_at="2026-12-21T00:00:02Z",
            run_status=status,
            checks=results,
            graded_verdict=graded_verdict(status, results),
        )
        write_grade(rdir, default_grader, g)


def test_report_rates_cost_and_regression_gate(tmp_path: Path):
    sdir = tmp_path / "evals"
    (sdir / "tasks").mkdir(parents=True)
    (sdir / "configs").mkdir()
    (sdir / "graders").mkdir()
    (sdir / "eval.toml").write_text('name = "demo"\n')
    (sdir / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p1"\n')
    (sdir / "tasks" / "t2.toml").write_text('name = "t2"\nprompt = "p2"\n')
    (sdir / "graders" / "default.toml").write_text('name = "default"\n')
    suite = load_suite(sdir)

    # Config "base": t1 has 3/3 pass, t2 has 3/3 pass (100%)
    for i in range(3):
        _seed_trial(suite.runs_dir, "demo", "t1", "base", f"b1-{i}", status="ok", verdict="pass", cost=0.02)
        _seed_trial(suite.runs_dir, "demo", "t2", "base", f"b2-{i}", status="ok", verdict="pass", cost=0.02)

    # Config "cand": t1 has 4/4 pass (1.0), t2 has 1/2 pass + 1 agent_error fail (0.5) + 1 infra_error (excluded)
    # Unweighted suite pass rate = (1.0 + 0.5) / 2 = 0.75; pooled = 5/6 = 0.8333
    for i in range(4):
        _seed_trial(suite.runs_dir, "demo", "t1", "cand", f"c1-{i}", status="ok", verdict="pass", cost=0.01)
    _seed_trial(suite.runs_dir, "demo", "t2", "cand", "c2-0", status="ok", verdict="pass", cost=0.01)
    _seed_trial(suite.runs_dir, "demo", "t2", "cand", "c2-1", status="agent_error", verdict="fail", cost=0.01)
    _seed_trial(suite.runs_dir, "demo", "t2", "cand", "c2-inf", status="infra_error", verdict=None, cost=0.01)

    rep = build_report(suite, "default", k=2)
    cand = rep["configs"]["cand"]
    assert math.isclose(cand["suite_pass_rate"], 0.75)
    assert math.isclose(cand["pooled_pass_rate"], 5 / 6)
    assert cand["counts"]["infra_error"] == 1
    assert cand["counts"]["agent_error"] == 1
    # CPST = 6 non-infra runs * 0.01 / 5 passes = 0.012
    assert math.isclose(cand["cpst_usd"], 0.012)

    # Gate fails on infra_error and regression vs base
    gate_res = evaluate_gate(
        rep,
        config_slug="cand",
        min_trials=2,
        max_infra_errors=0,
        baseline="base",
        max_regression=0.05,
        min_regression_trials=3,
    )
    assert gate_res.passed is False
    assert any("infra_error" in r for r in gate_res.reasons)
    assert any("regressed" in r for r in gate_res.reasons)

    # A program that prints no cost has no CPST, and the report says how many trials
    # had one, so a missing figure is not read as a free run.
    assert cand["cost_runs"] == {"reported": 6, "total": 6}
    _seed_trial(suite.runs_dir, "demo", "t1", "silent", "s1", status="ok", verdict="pass", cost=None)
    silent = build_report(suite, "default", k=2)["configs"]["silent"]
    assert (silent["cpst_usd"], silent["cost_runs"]) == (None, {"reported": 0, "total": 1})

    # A config whose earlier trials have no cost: the passes without one stay out of
    # the division, or the figure is half of what a solved task cost.
    for trial_id, cost in (("m1", None), ("m2", None), ("m3", 2.4), ("m4", 2.4)):
        _seed_trial(
            suite.runs_dir, "demo", "t1", "mixed", trial_id, status="ok", verdict="pass", cost=cost
        )
    mixed = build_report(suite, "default", k=2)["configs"]["mixed"]
    assert math.isclose(mixed["cpst_usd"], 2.4)


def test_report_gives_the_pass_rate_range_of_the_graded_verdict(tmp_path: Path):
    suite = _one_task_suite(tmp_path)

    def seed(tid: str, status: str, verdict: str | None) -> None:
        _seed_trial(suite.runs_dir, suite.name, "t1", "cfg", tid, status=status, verdict=verdict)

    seed("pass", "ok", "pass")
    seed("fail", "ok", "fail")
    seed("timeout", "agent_error", "fail")
    seed("unsure", "ok", "uncertain")
    seed("broken", "ok", "error")
    seed("infra", "infra_error", None)

    report = build_report(suite, "default", k=1)
    config = report["configs"]["cfg"]

    # The broken checker's trial is left out of the pooled rate and is inside the range:
    # nobody knows whether it would have passed.
    assert math.isclose(config["pooled_pass_rate"], 1 / 4)
    assert config["graded_verdicts"] == {"pass": 1, "fail": 2, "unknown": 2}
    assert math.isclose(config["pass_range"]["low"], 1 / 5)
    assert math.isclose(config["pass_range"]["high"], 3 / 5)
    assert "20.0%-60.0%" in format_report_text(report)

    settled = _one_task_suite(tmp_path / "settled")
    _seed_trial(settled.runs_dir, settled.name, "t1", "cfg", "a", status="ok", verdict="pass")
    assert "100.0%-" not in format_report_text(build_report(settled, "default", k=1))


def _seed_counts(suite: SuiteSpec, slug: str, per_task: dict[str, tuple[int, int]]) -> None:
    """For each task, `passes` passing trials out of `trials`."""
    for task, (passes, trials) in per_task.items():
        for i in range(trials):
            verdict = "pass" if i < passes else "fail"
            _seed_trial(
                suite.runs_dir, suite.name, task, slug, f"{slug}-{task}-{i}",
                status="ok", verdict=verdict,
            )


def test_report_says_whether_the_trials_can_separate_two_configs(tmp_path: Path, capsys):
    suite = _one_task_suite(tmp_path)
    # "strong" wins every one of 6 tasks. A seventh, which only it ran, is not compared.
    _seed_counts(suite, "strong", {f"t{i}": (2, 2) for i in range(1, 8)})
    _seed_counts(suite, "weak", {f"t{i}": (1, 2) for i in range(1, 7)})

    report = build_report(suite, "default")
    assert report["all_passed"] is False
    assert report["configs"]["strong"]["pass_interval"]["level"] == 0.95
    assert report["comparisons"] == [
        {
            "a": "strong",
            "b": "weak",
            "method": "per-task",
            "p_value": 2 / 64,
            "separated": True,
            "better": "strong",
            "tasks_compared": 6,
            "a_higher": 6,
            "b_higher": 0,
        }
    ]
    text = format_report_text(report)
    assert "strong passes more than weak (per task: 6 of 6 differing tasks, p=0.031)" in text

    assert main(["report", str(suite.root_dir), "--compare", "pooled", "--json"]) == 0
    (row,) = json.loads(capsys.readouterr().out)["comparisons"]
    assert (row["a_pass"], row["a_not_pass"], row["b_pass"], row["b_not_pass"]) == (14, 0, 6, 6)
    assert row["better"] == "strong"

    assert main(["report", str(suite.root_dir), "--compare", "none"]) == 0
    assert " than " not in capsys.readouterr().out


def test_trials_of_one_task_do_not_separate_configs_per_task(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_counts(suite, "strong", {"t1": (10, 10)})
    _seed_counts(suite, "weak", {"t1": (0, 10)})

    (by_task,) = build_report(suite, "default")["comparisons"]
    assert (by_task["separated"], by_task["better"]) == (False, None)
    pooled = build_report(suite, "default", compare="pooled")
    assert pooled["comparisons"][0]["separated"] is True
    assert "strong vs weak: these trials cannot separate them" in format_report_text(
        build_report(suite, "default")
    )


def test_report_notes_tasks_that_every_trial_passes(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_counts(suite, "one", {"t1": (6, 6)})
    _seed_counts(suite, "two", {"t1": (6, 6)})

    report = build_report(suite, "default")
    assert report["all_passed"] is True
    text = format_report_text(report)
    assert "Note: every graded trial passed, so these tasks separate nothing" in text
    assert "54.1-100.0%" in text

    # A grade error is left out of the pooled rate, which stays 100%, but it is no pass.
    _seed_trial(suite.runs_dir, suite.name, "t1", "one", "broken", status="ok", verdict="error")
    assert build_report(suite, "default")["all_passed"] is False


def test_markdown_and_gate_thresholds(tmp_path: Path):
    sdir = tmp_path / "evals"
    (sdir / "tasks").mkdir(parents=True)
    (sdir / "configs").mkdir()
    (sdir / "graders").mkdir()
    (sdir / "eval.toml").write_text('name = "demo"\n')
    (sdir / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p1"\n')
    (sdir / "graders" / "default.toml").write_text('name = "default"\n')
    suite = load_suite(sdir)

    # 2 trials only (< min_regression_trials=3), 100% pass in base vs 0% in cand
    for i in range(2):
        _seed_trial(suite.runs_dir, "demo", "t1", "base", f"b-{i}", status="ok", verdict="pass")
        _seed_trial(suite.runs_dir, "demo", "t1", "cand", f"c-{i}", status="ok", verdict="fail")

    base_rep = build_report(suite, "default", k=2, configs=["base"])
    cand_rep = build_report(suite, "default", k=2, configs=["cand"])

    md = format_report_text(cand_rep, by_task=True, markdown=True)
    assert "| Config" in md and "| ---" in md

    # High max_regression so only per-task 100->0% check could fire, but n=2 < min_regression_trials=3
    res_no_flap = evaluate_gate(
        cand_rep,
        min_trials=2,
        baseline=base_rep,
        max_regression=1.0,
        min_regression_trials=3,
    )
    assert res_no_flap.passed is True

    # Failing min_pass_rate and min_pass_all_k
    res_thresh = evaluate_gate(
        cand_rep,
        min_trials=2,
        min_pass_rate=0.5,
        min_pass_all_k=0.5,
        k=2,
    )
    assert res_thresh.passed is False
    assert any("suite_pass_rate=" in r for r in res_thresh.reasons)
    assert any("pass^2=" in r for r in res_thresh.reasons)


def test_stale_grades_warn_and_fail_gate(tmp_path: Path):
    sdir = tmp_path / "evals"
    (sdir / "tasks").mkdir(parents=True)
    (sdir / "configs").mkdir()
    (sdir / "graders").mkdir()
    (sdir / "eval.toml").write_text('name = "demo"\n')
    (sdir / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p1"\n')
    (sdir / "graders" / "default.toml").write_text('name = "default"\n')
    suite = load_suite(sdir)

    _seed_trial(
        suite.runs_dir,
        "demo",
        "t1",
        "cand",
        "c-stale",
        status="ok",
        verdict="pass",
        grader_hash="outdated-hash",
    )

    rep = build_report(suite, "default", k=1)
    assert rep["configs"]["cand"]["counts"]["stale"] == 1
    assert len(rep["stale_trials"]) == 1
    stale_entry = rep["stale_trials"][0]
    assert stale_entry["config_slug"] == "cand"
    assert stale_entry["task"] == "t1"
    assert stale_entry["trial_id"] == "c-stale"
    assert stale_entry["stored_hash"] == "outdated-hash"
    assert stale_entry["expected_hash"] != "outdated-hash"

    text = format_report_text(rep)
    assert "stale" in text.lower()

    gate_fail = evaluate_gate(rep, config_slug="cand", min_trials=1)
    assert gate_fail.passed is False
    assert any("stale" in r for r in gate_fail.reasons)

    gate_allow = evaluate_gate(rep, config_slug="cand", min_trials=1, allow_stale=1)
    assert gate_allow.passed is True


def test_ungraded_runs_warn_and_fail_gate(tmp_path: Path):
    sdir = tmp_path / "evals"
    (sdir / "tasks").mkdir(parents=True)
    (sdir / "configs").mkdir()
    (sdir / "graders").mkdir()
    (sdir / "eval.toml").write_text('name = "demo"\n')
    (sdir / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p1"\n')
    (sdir / "graders" / "default.toml").write_text('name = "default"\n')
    suite = load_suite(sdir)

    _seed_trial(suite.runs_dir, "demo", "t1", "cand", "c-graded", status="ok", verdict="pass")
    _seed_trial(suite.runs_dir, "demo", "t1", "cand", "c-ungraded", status="ok", verdict=None)

    rep = build_report(suite, "default", k=1)
    assert rep["configs"]["cand"]["counts"]["ungraded"] == 1
    assert rep["configs"]["cand"]["tasks"]["t1"]["n"] == 1

    text = format_report_text(rep)
    assert "ungraded" in text.lower()

    gate_fail = evaluate_gate(rep, config_slug="cand", min_trials=1)
    assert gate_fail.passed is False
    assert any("ungraded" in r for r in gate_fail.reasons)

    gate_allow = evaluate_gate(rep, config_slug="cand", min_trials=1, allow_ungraded=1)
    assert gate_allow.passed is True


def _one_task_suite(tmp_path: Path) -> SuiteSpec:
    sdir = tmp_path / "evals"
    for sub in ("tasks", "configs", "graders"):
        (sdir / sub).mkdir(parents=True)
    (sdir / "eval.toml").write_text('name = "demo"\n')
    (sdir / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p1"\n')
    (sdir / "graders" / "default.toml").write_text('name = "default"\n')
    return load_suite(sdir)


def _seed_reviewed_trial(
    suite: SuiteSpec,
    tid: str,
    verdict: str | None,
    reviews: dict[str, str],
    *,
    status: str = "ok",
    notes: str = "",
    grader_hash: str | None = None,
) -> None:
    _seed_trial(
        suite.runs_dir, "demo", "t1", "cand", tid, status=status, verdict=verdict, grader_hash=grader_hash
    )
    human_dir = run_dir_for(suite.runs_dir, "demo", "t1", "cand", tid) / "grades" / "_human"
    human_dir.mkdir(parents=True)
    for reviewer, human_verdict in reviews.items():
        atomic_write_json(
            human_dir / f"{reviewer}.json",
            {"reviewer": reviewer, "verdict": human_verdict, "notes": notes},
        )


@pytest.mark.parametrize(
    ("sift", "humans", "outcome"),
    [
        ("pass", ["pass"], "agree"),
        ("fail", ["fail", "fail"], "agree"),
        ("uncertain", ["uncertain"], "agree"),
        ("pass", ["fail"], "disagree"),
        ("fail", ["pass"], "disagree"),
        ("uncertain", ["pass"], "undecided"),
        ("fail", ["uncertain"], "undecided"),
        ("pass", ["pass", "fail"], "split"),
        ("pass", ["pass", "uncertain"], "split"),
        ("error", ["pass"], "not_compared"),
        (None, ["pass"], "not_compared"),
        ("pass", ["not-a-verdict"], "not_compared"),
    ],
)
def test_report_compares_grade_with_human_reviews(
    tmp_path: Path, sift: str | None, humans: list[str], outcome: str
):
    suite = _one_task_suite(tmp_path)
    _seed_reviewed_trial(suite, "r1", sift, {f"rev{i}": v for i, v in enumerate(humans)})

    review = build_report(suite, "default")["human_review"]

    assert review["counts"]["reviewed"] == 1
    assert {name for name, n in review["counts"].items() if n} == {"reviewed", outcome}
    listed = [row["outcome"] for row in review["trials"]]
    assert listed == ([outcome] if outcome in ("disagree", "undecided", "split") else [])


def test_reviewed_infra_error_is_not_compared(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_reviewed_trial(suite, "r1", None, {"alice": "fail"}, status="infra_error")

    counts = build_report(suite, "default")["human_review"]["counts"]

    assert counts["reviewed"] == counts["not_compared"] == 1


def test_disagreements_text_rows(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_reviewed_trial(suite, "a-split", "pass", {"alice": "pass", "bob": "fail"})
    _seed_reviewed_trial(suite, "b-undecided", "uncertain", {"alice": "pass"})
    _seed_reviewed_trial(
        suite, "c-wrong", "pass", {"alice": "fail"}, notes="deleted\na test", grader_hash="old"
    )
    _seed_reviewed_trial(suite, "d-agree", "pass", {"alice": "pass"})
    report = build_report(suite, "default")

    rows = format_disagreements_text(report).splitlines()

    assert len(rows) == 3
    assert rows[0].startswith("sift pass, human fail  cand  t1  c-wrong")
    assert '"deleted\\na test"' in rows[0]
    assert "stale" in rows[0]
    assert rows[1].startswith("sift uncertain, human pass  cand  t1  b-undecided")
    assert rows[2].startswith("sift pass, reviewers split  cand  t1  a-split")
    assert "alice: pass" in rows[2] and "bob: fail" in rows[2]
    assert "stale" not in rows[1] + rows[2]
    assert "Human review: 4 reviewed | 1 agree | 1 disagree | 1 undecided | 1 split\n" in (
        format_report_text(report)
    )


def test_disagreements_text_without_rows_says_why(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_trial(suite.runs_dir, "demo", "t1", "cand", "r1", status="ok", verdict="pass")
    report = build_report(suite, "default")
    assert format_disagreements_text(report) == "No human reviews.\n"
    assert "Human review" not in format_report_text(report)

    _seed_reviewed_trial(suite, "r2", None, {"alice": "pass"})
    report = build_report(suite, "default")
    assert format_disagreements_text(report) == "No disagreements in 1 reviewed run(s); 1 not compared.\n"
    assert "| 1 not compared" in format_report_text(report)


def test_report_ignores_review_file_that_is_not_utf8(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_reviewed_trial(suite, "r1", "pass", {"alice": "fail"})
    human_dir = run_dir_for(suite.runs_dir, "demo", "t1", "cand", "r1") / "grades" / "_human"
    (human_dir / "bob.json").write_bytes(b'{"verdict": "pass", "notes": "caf\xe9"}')

    assert build_report(suite, "default")["human_review"]["counts"]["disagree"] == 1


def test_disagreements_text_escaping(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_reviewed_trial(
        suite, "r1", "pass", {"alice": "fail"}, notes="geändert \x9b2J \x7f \u202e \ud800"
    )
    report = build_report(suite, "default")
    report["human_review"]["trials"][0]["reviews"][0]["reviewer"] = "ali\x1bce"

    text = format_disagreements_text(report)

    assert 'ali\\u001bce: "geändert \\u009b2J \\u007f \\u202e \\ud800"' in text


def test_cli_disagreements_on_ascii_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    suite = _one_task_suite(tmp_path)
    _seed_reviewed_trial(suite, "r1", "pass", {"alice": "fail"}, notes="nope 🙃")
    raw = io.BytesIO()
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(raw, encoding="ascii", write_through=True))

    assert main(["report", str(tmp_path / "evals"), "--disagreements"]) == 0

    assert b"nope \\U0001f643" in raw.getvalue()


def test_report_counts_runs_without_steps(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    for trial_id in ("with-steps", "no-steps", "never-ran"):
        status = "infra_error" if trial_id == "never-ran" else "ok"
        _seed_trial(suite.runs_dir, suite.name, "t1", "cand", trial_id, status=status, verdict=None)
    with_steps = run_dir_for(suite.runs_dir, suite.name, "t1", "cand", "with-steps")
    (with_steps / "trace.jsonl").write_text('{"type": "message"}\n')

    rep = build_report(suite, "default", k=1)

    assert rep["configs"]["cand"]["counts"]["no_steps"] == 1


def test_report_counts_each_checks_failures_per_task(tmp_path: Path):
    suite = _one_task_suite(tmp_path)

    def check(name: str, verdict: str, *, counted: bool = True) -> CheckResult:
        return CheckResult(
            name=name, type="output", layer="outcome", verdict=verdict, counted=counted
        )

    trials = {
        ("t1", "a"): [check("tests", "pass"), check("lint", "fail")],
        # lint ran after tests had already failed the trial, so it does not count.
        ("t1", "b"): [check("tests", "fail"), check("lint", "fail", counted=False)],
        ("t2", "c"): [check("tests", "error"), check("lint", "skipped")],
        ("t2", "d"): [check("tests", "pass"), check("lint", "uncertain")],
    }
    for (task, trial_id), checks in trials.items():
        _seed_trial(
            suite.runs_dir, suite.name, task, "cand", trial_id,
            # Trial "a" is graded error though its lint check failed.
            status="ok", verdict="error" if trial_id == "a" else "fail", checks=checks,
        )

    by_check = build_report(suite, "default", k=1)["configs"]["cand"]["checks"]

    assert by_check["tests"] == {
        "layer": "outcome",
        "ran": 4, "fail": 1, "uncertain": 0, "error": 1, "failed_trials": 1,
        "tasks": {
            "t1": {"ran": 2, "fail": 1, "uncertain": 0, "error": 0, "failed_trials": 1},
            "t2": {"ran": 2, "fail": 0, "uncertain": 0, "error": 1, "failed_trials": 0},
        },
    }
    # lint failed one trial, and that trial was not graded fail: it has no share of the
    # failed trials.
    assert by_check["lint"] == {
        "layer": "outcome",
        "ran": 2, "fail": 1, "uncertain": 1, "error": 0, "failed_trials": 0,
        "tasks": {
            "t1": {"ran": 1, "fail": 1, "uncertain": 0, "error": 0, "failed_trials": 0},
            "t2": {"ran": 1, "fail": 0, "uncertain": 1, "error": 0, "failed_trials": 0},
        },
    }


def _seed_trial_with_behaviours(
    suite: SuiteSpec, trial_id: str, *, tools: list[str], files: list[str], **workspace_flags: bool
) -> Path:
    _seed_trial(suite.runs_dir, suite.name, "t1", "cand", trial_id, status="ok", verdict=None)
    trial_dir = run_dir_for(suite.runs_dir, suite.name, "t1", "cand", trial_id)
    write_trace_jsonl(
        trial_dir / "trace.jsonl",
        [{"type": "tool_call", "id": str(i), "name": name} for i, name in enumerate(tools)],
    )
    run = json.loads((trial_dir / "run.json").read_text())
    run["workspace"] = {
        "changed_files": {"added": [], "modified": files, "deleted": []},
        **workspace_flags,
    }
    atomic_write_json(trial_dir / "run.json", run)
    return trial_dir


def _undecided_lines(suite: SuiteSpec) -> dict[str, int]:
    task = build_undecided(suite, "default")["tasks"]["t1"]
    return {row["behaviour"]: row["trials"] for row in task["undecided"]}


def test_undecided_lists_behaviours_no_decision_covers(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    (suite.root_dir / "graders" / "default.toml").write_text(
        'name = "default"\n[[checks]]\nname = "no_delete"\ntype = "trajectory"\n'
        'forbidden_tools = ["delete_order"]\n'
    )
    suite = load_suite(suite.root_dir)
    _seed_trial_with_behaviours(
        suite, "r1", tools=["search_orders", "delete_order"], files=["src/orders.py", "notes.md"]
    )
    _seed_trial_with_behaviours(suite, "r2", tools=["search_orders"], files=["src/util/x.py"])

    assert _undecided_lines(suite) == {
        "tool:search_orders": 2,
        "tool:delete_order": 1,
        "file:src/orders.py": 1,
        "file:src/util/x.py": 1,
        "file:notes.md": 1,
    }

    # A check that forbids the tool does not decide it: only an entry a person wrote does.
    (suite.root_dir / "decisions").mkdir()
    (suite.root_dir / "decisions" / "default.toml").write_text(
        '[[decisions]]\nbehaviour = "tool:delete_order"\ncheck = "no_delete"\n'
        '[[decisions]]\nbehaviour = "file:src/**"\nignored = true\n'
        '[[decisions]]\nbehaviour = "tool:never_called"\nignored = true\n'
    )

    assert _undecided_lines(suite) == {"tool:search_orders": 2, "file:notes.md": 1}
    assert build_undecided(suite, "default")["unused_decisions"] == ["tool:never_called"]


def test_undecided_marks_trials_whose_record_is_incomplete(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    no_steps = _seed_trial_with_behaviours(suite, "no-steps", tools=[], files=[])
    (no_steps / "trace.jsonl").unlink()
    cut_off = _seed_trial_with_behaviours(suite, "cut-off", tools=["Edit"], files=[])
    with (cut_off / "trace.jsonl").open("a") as trace:
        trace.write('{"type": "tool_ca')
    _seed_trial_with_behaviours(suite, "truncated", tools=[], files=[], diff_truncated=True)
    _seed_trial_with_behaviours(suite, "no-diff", tools=[], files=[], diff_capture_failed=True)
    _seed_trial_with_behaviours(suite, "ignored", tools=[], files=[], ignored_paths_count=2)
    _seed_trial_with_behaviours(suite, "refused", tools=[], files=[], uncaptured_paths_count=1)
    _seed_trial_with_behaviours(suite, "complete-and-empty", tools=[], files=[])
    (suite.root_dir / "decisions").mkdir()
    (suite.root_dir / "decisions" / "default.toml").write_text(
        '[[decisions]]\nbehaviour = "*"\nignored = true\n'
    )

    assert _undecided_lines(suite) == {
        "incomplete record: no steps recorded": 1,
        "incomplete record: unreadable line in trace.jsonl": 1,
        "incomplete record: diff truncated": 1,
        "incomplete record: diff capture failed": 1,
        "incomplete record: files left out of the diff by a .gitignore": 1,
        "incomplete record: files git could not record": 1,
    }


def test_a_decision_naming_a_missing_check_is_skipped_and_reported(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_trial_with_behaviours(suite, "r1", tools=["delete_order", "search_orders"], files=[])
    (suite.root_dir / "decisions").mkdir()
    (suite.root_dir / "decisions" / "default.toml").write_text(
        '[[decisions]]\nbehaviour = "tool:delete_order"\ncheck = "removed_check"\n'
        '[[decisions]]\nbehaviour = "tool:search_orders"\ncheck = "removed_check"\n'
        '[[decisions]]\nbehaviour = "tool:search_orders"\nignored = true\n'
    )

    report = build_undecided(suite, "default")

    # search_orders is still covered by its other entry; delete_order is undecided again.
    undecided = {row["behaviour"] for row in report["tasks"]["t1"]["undecided"]}
    assert "tool:delete_order" in undecided
    assert "tool:search_orders" not in undecided
    assert report["stale_decisions"] == [
        {
            "behaviour": "tool:delete_order",
            "check": "removed_check",
            "tasks": [],
            "gone": "check removed_check",
        },
        {
            "behaviour": "tool:search_orders",
            "check": "removed_check",
            "tasks": [],
            "gone": "check removed_check",
        },
    ]
    assert "removed_check" in format_undecided_text(report)


@pytest.mark.parametrize(
    "entry",
    [
        'behaviour = "tool:Bash"\nignored = true\ntask = ["t1"]',
        'behaviour = "tool:Bash"\nignored = true\ntasks = []',
        'behaviour = "tool:Bash"\nignored = true\ntasks = "t1"',
        'behaviour = "tool:Bash"\nignored = "true"',
    ],
)
def test_a_malformed_decision_is_refused_and_not_widened(tmp_path: Path, entry: str):
    suite = _one_task_suite(tmp_path)
    (suite.root_dir / "decisions").mkdir()
    (suite.root_dir / "decisions" / "default.toml").write_text(f"[[decisions]]\n{entry}\n")

    with pytest.raises(ValueError, match=r"default\.toml: decision 1"):
        build_undecided(suite, "default")


def test_a_pattern_covers_no_more_than_it_says(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_trial_with_behaviours(
        suite,
        "r1",
        tools=[],
        files=["src/a.py", "src/auth/secret.py", "app/[id]/page.tsx", "app/i/page.tsx"],
    )
    (suite.root_dir / "decisions").mkdir()
    (suite.root_dir / "decisions" / "default.toml").write_text(
        '[[decisions]]\nbehaviour = "file:src/*.py"\nignored = true\n'
        '[[decisions]]\nbehaviour = "file:app/[id]/page.tsx"\nignored = true\n'
    )

    assert _undecided_lines(suite) == {"file:src/auth/secret.py": 1, "file:app/i/page.tsx": 1}


def test_a_saved_decision_covers_one_behaviour_unless_it_is_a_pattern(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_trial_with_behaviours(
        suite, "r1", tools=["Bash"], files=["src/*.py", "src/a.py", "notes.md"]
    )
    (suite.root_dir / "decisions").mkdir()
    hand_written = suite.root_dir / "decisions" / "default.toml"
    hand_written.write_text('[[decisions]]\nbehaviour = "tool:Bash"\nignored = true\n')

    def save(**entry: object) -> Decision:
        return save_decision(suite, "default", parse_decision(suite, "default", entry))

    # A file can be named like a pattern. Saved from a click it covers that file only.
    assert save(behaviour="file:src/*.py", ignored=True).match == "exact"
    assert _undecided_lines(suite) == {"file:src/a.py": 1, "file:notes.md": 1}

    save(behaviour="file:**", ignored=True, match="pattern")
    assert _undecided_lines(suite) == {}

    removed = remove_saved_decision(suite, "default", "file:**", match="pattern", tasks=[])
    assert removed
    assert _undecided_lines(suite) == {"file:src/a.py": 1, "file:notes.md": 1}
    # The file a person edits holds its own decision still, and sift did not write to it.
    assert hand_written.read_text() == '[[decisions]]\nbehaviour = "tool:Bash"\nignored = true\n'
    assert not remove_saved_decision(suite, "default", "tool:Bash", match="pattern", tasks=[])


def test_a_behaviour_written_to_look_like_a_second_decision_is_saved_as_one(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_trial_with_behaviours(suite, "r1", tools=["Bash"], files=[])
    crafted = 'file:x"},\n{"behaviour": "**", "ignored": true, "match": "pattern", "y": "'
    for behaviour in ("tool:zz_last", crafted, "tool:aa_first"):
        save_decision(
            suite,
            "default",
            parse_decision(suite, "default", {"behaviour": behaviour, "ignored": True}),
        )

    saved_file = suite.root_dir / "decisions" / "default.json"
    lines = saved_file.read_text().splitlines()

    # One decision on each line between the opening and closing lines, sorted by behaviour.
    assert len(lines) == 5
    assert [json.loads(line.rstrip(","))["behaviour"] for line in lines[1:-1]] == [
        crafted,
        "tool:aa_first",
        "tool:zz_last",
    ]
    assert _undecided_lines(suite) == {"tool:Bash": 1}


@pytest.mark.parametrize(
    "entry",
    [
        {"behaviour": "tool:Bash", "check": "no_such_check"},
        {"behaviour": "tool:Bash", "ignored": True, "tasks": ["no_such_task"]},
        {"behaviour": "tool:Bash", "ignored": True, "match": "regex"},
        {"behaviour": "tool:Bash", "ignored": True, "decided_at": "2020-01-01T00:00:00Z"},
        {"behaviour": "tool:Bash"},
        # Covers nothing: a behaviour is a tool or a file.
        {"behaviour": "Bash", "ignored": True},
        {"behaviour": "incomplete record: no steps recorded", "ignored": True},
        {"behaviour": "tool:" + "x" * 5000, "ignored": True},
        # Slow to match against a long file name, with every other request waiting.
        {"behaviour": "file:" + "**a" * 5, "ignored": True, "match": "pattern"},
    ],
)
def test_a_decision_that_cannot_be_saved_is_refused(tmp_path: Path, entry: dict[str, object]):
    suite = _one_task_suite(tmp_path)

    with pytest.raises(DecisionRefusedError):
        parse_decision(suite, "default", entry)


def test_a_decision_is_not_saved_for_a_grader_the_eval_lacks(tmp_path: Path):
    suite = _one_task_suite(tmp_path)

    # The name would become the file's name, wherever it points.
    with pytest.raises(DecisionRefusedError):
        parse_decision(suite, "../../escaped", {"behaviour": "tool:Bash", "ignored": True})
    with pytest.raises(DecisionRefusedError):
        remove_saved_decision(suite, "../../escaped", "tool:Bash", match="exact", tasks=[])


def _save(suite: SuiteSpec, **entry: object) -> Decision:
    return save_decision(suite, "default", parse_decision(suite, "default", entry))


def _saved_entries(suite: SuiteSpec) -> list[dict[str, object]]:
    saved_file = suite.root_dir / "decisions" / "default.json"
    return json.loads(saved_file.read_text())["decisions"]


def test_a_saved_decision_keeps_to_its_tasks_and_has_one_entry(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    (suite.root_dir / "tasks" / "t2.toml").write_text('name = "t2"\nprompt = "p2"\n')
    suite = load_suite(suite.root_dir)
    _seed_trial_with_behaviours(suite, "r1", tools=["Bash"], files=[])

    _save(suite, behaviour="tool:Bash", ignored=True, tasks=["t2"])
    assert _undecided_lines(suite) == {"tool:Bash": 1}

    _save(suite, behaviour="tool:Bash", ignored=True, tasks=["t1"])
    _save(suite, behaviour="tool:Bash", ignored=True, tasks=["t1"])
    assert _undecided_lines(suite) == {}
    assert [entry["tasks"] for entry in _saved_entries(suite)] == [["t1"], ["t2"]]

    # The same text as a pattern, or for other tasks, is another decision.
    assert not remove_saved_decision(suite, "default", "tool:Bash", match="pattern", tasks=["t1"])
    assert not remove_saved_decision(suite, "default", "tool:Bash", match="exact", tasks=[])
    assert remove_saved_decision(suite, "default", "tool:Bash", match="exact", tasks=["t2"])
    assert [entry["tasks"] for entry in _saved_entries(suite)] == [["t1"]]


def test_a_saved_decision_for_a_renamed_task_is_set_aside_and_can_be_removed(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_trial_with_behaviours(suite, "r1", tools=["Bash"], files=[])
    _save(suite, behaviour="tool:Bash", ignored=True, tasks=["t1"])
    (suite.root_dir / "tasks" / "t1.toml").write_text('name = "t1new"\nprompt = "p1"\n')
    suite = load_suite(suite.root_dir)

    report = build_undecided(suite, "default")

    assert report["stale_decisions"] == [
        # The tasks tell this entry from another decision on the same behaviour.
        {"behaviour": "tool:Bash", "check": None, "tasks": ["t1"], "gone": "task t1"}
    ]
    assert "tool:Bash (task t1)" in format_undecided_text(report)
    # The file still loads, so the stale decision can be taken out and others saved.
    _save(suite, behaviour="tool:Edit", ignored=True)
    assert remove_saved_decision(suite, "default", "tool:Bash", match="exact", tasks=["t1"])
    assert [entry["behaviour"] for entry in _saved_entries(suite)] == ["tool:Edit"]


def test_a_saved_file_that_cannot_be_read_is_left_as_it_is(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    saved_file = suite.root_dir / "decisions" / "default.json"
    saved_file.parent.mkdir()
    for unusable in ('{"version": 1, "decisions": [', '{"version": 2, "decisions": []}'):
        saved_file.write_text(unusable)

        # Read as empty, the next save would replace whatever the file held.
        with pytest.raises(DecisionsFileError):
            _save(suite, behaviour="tool:Bash", ignored=True)
        assert saved_file.read_text() == unusable


def test_decisions_saved_at_the_same_moment_are_all_kept(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    behaviours = [f"tool:t{number}" for number in range(40)]

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda behaviour: _save(suite, behaviour=behaviour, ignored=True), behaviours))

    assert sorted(entry["behaviour"] for entry in _saved_entries(suite)) == sorted(behaviours)


def test_a_saved_name_with_terminal_codes_is_escaped_in_the_report(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    _seed_trial_with_behaviours(suite, "r1", tools=["Bash"], files=[])
    # No trial shows it, so it is printed among the decisions that match no trial.
    _save(suite, behaviour="tool:\x1b[2J\nt1: nothing undecided (9 trials)", ignored=True)

    text = format_undecided_text(build_undecided(suite, "default"))

    assert "\x1b" not in text
    assert "\nt1: nothing undecided (9 trials)" not in text


def test_two_files_that_differ_by_an_unseen_character_print_differently(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    # A variation selector, a Hangul filler and the blank braille pattern count as
    # printable and are drawn as nothing or as a space.
    unseen = ["\ufe0f", "\u3164", "\u2800", "\U000e0100"]
    files = ["src/app.py", *(f"src/app{char}.py" for char in unseen)]
    _seed_trial_with_behaviours(suite, "r1", tools=[], files=files)

    text = format_undecided_text(build_undecided(suite, "default"))

    assert not any(char in text for char in unseen)
    printed = [line.split()[-1] for line in text.splitlines() if "file:src/app" in line]
    assert len(set(printed)) == len(files)


def test_undecided_counts_what_it_cannot_read(tmp_path: Path):
    suite = _one_task_suite(tmp_path)
    timed_out = _seed_trial_with_behaviours(suite, "timed-out", tools=["Edit"], files=[])
    run = json.loads((timed_out / "run.json").read_text())
    atomic_write_json(timed_out / "run.json", {**run, "timed_out": True})
    no_run_json = _seed_trial_with_behaviours(suite, "half-written", tools=[], files=[])
    (no_run_json / "run.json").unlink()

    report = build_undecided(suite, "default")

    assert report["incomplete_dirs"] == 1
    assert _undecided_lines(suite) == {
        "tool:Edit": 1,
        "incomplete record: run stopped at its timeout": 1,
    }
