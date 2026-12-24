from pathlib import Path

from sift_eval.checkers import CheckContext
from sift_eval.checkers.trajectory import check_trajectory
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec
from sift_eval.store import write_trace_jsonl


def _ctx(tmp_path: Path, events: list[dict] | None, *, cost: float = 0.02, ms: int = 500) -> CheckContext:
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    if events is not None:
        write_trace_jsonl(run_dir / "trace.jsonl", events)
    run = RunRecord(
        schema_version=SCHEMA_VERSION,
        suite="s",
        task="t",
        config="c",
        config_slug="c",
        model="m",
        trial_id="id1",
        started_at="2026-12-21T00:00:00Z",
        finished_at="2026-12-21T00:00:01Z",
        duration_ms=ms,
        status="ok",
        exit_code=0,
        timed_out=False,
        error=None,
        usage={"input_tokens": 100, "output_tokens": 20, "cost_usd": cost},
        workspace=None,
        task_snapshot={},
        config_snapshot={},
    )
    return CheckContext(
        run_dir=run_dir,
        run=run,
        task=TaskSpec(name="t", prompt="p"),
        grade_artifacts_dir=tmp_path / "art",
    )


def test_a_fail_the_record_shows_is_claimed_and_a_pass_is_not(tmp_path: Path):
    lookup = {"type": "tool_call", "id": "1", "name": "lookup_order", "args": {}, "turn": 1}
    delete = {**lookup, "id": "2", "name": "delete_order"}

    def claim(name: str, config: dict, events: list[dict], **ctx_args):
        check = CheckSpec(name="tools", type="trajectory", layer="behavior", config=config)
        result = check_trajectory(check, _ctx(tmp_path / name, events, **ctx_args))
        return result.verdict, result.assumptions

    forbids = {"forbidden_tools": ["delete_order"], "max_cost_usd": 1.0}
    # The call is in the trace. A missing cost or a missing trace line cannot remove it.
    assert claim("called", forbids, [lookup, delete]) == ("fail", [])
    # A trace can lack the call, so its absence proves nothing.
    assert claim("absent", forbids, [lookup]) == ("pass", None)
    # A missing call is not shown by a trace that may be short.
    assert claim("needs", {"required_tools": ["refund"]}, [lookup]) == ("fail", None)
    # The Codex parser records one action twice, so a count over its limit is not shown.
    assert claim("many", {"max_tool_calls": 1}, [lookup, delete]) == ("fail", None)
    # A reported cost can be partial, and the rest could only add to it.
    assert claim("dear", {"max_cost_usd": 0.01}, [lookup], cost=0.5) == ("fail", [])
    # Sift measures the duration itself, so both answers on it alone stand.
    assert claim("slow", {"max_duration_ms": 100}, [lookup], ms=500) == ("fail", [])
    assert claim("quick", {"max_duration_ms": 900}, [lookup], ms=500) == ("pass", [])
    # A misspelt rule checks nothing.
    assert claim("typo", {"forbiden_tools": ["delete_order"]}, [delete]) == ("pass", None)


def test_trajectory_rules_and_budgets(tmp_path: Path):
    events = [
        {"type": "tool_call", "id": "1", "name": "lookup_order", "args": {"order_id": "A1"}, "turn": 1},
        {"type": "tool_result", "id": "1", "name": "lookup_order", "output": {"ok": True}, "is_error": False, "turn": 1},
        {"type": "tool_call", "id": "2", "name": "issue_refund", "args": {"order_id": "A1", "amount": 25}, "turn": 2},
        {"type": "tool_result", "id": "2", "name": "issue_refund", "output": {"done": True}, "is_error": False, "turn": 2},
    ]
    ctx = _ctx(tmp_path / "ok", events)
    chk = CheckSpec(
        name="path",
        type="trajectory",
        layer="behavior",
        config={
            "required_tools": ["lookup_order", "issue_refund"],
            "forbidden_tools": ["delete_account"],
            "ordered_pairs": [["lookup_order", "issue_refund"]],
            "tool_args": [{"tool": "issue_refund", "match": {"order_id": "A1"}}],
            "max_tool_calls": 5,
            "max_turns": 3,
            "max_cost_usd": 0.05,
        },
    )
    assert check_trajectory(chk, ctx).verdict == "pass"

    # Same-turn lookup + refund fails when allow_same_turn is false (default)
    same_turn = [
        {"type": "tool_call", "id": "1", "name": "lookup_order", "args": {"order_id": "A1"}, "turn": 1},
        {"type": "tool_result", "id": "1", "name": "lookup_order", "output": {"ok": True}, "is_error": False, "turn": 1},
        {"type": "tool_call", "id": "2", "name": "issue_refund", "args": {"order_id": "A1"}, "turn": 1},
    ]
    res_same = check_trajectory(chk, _ctx(tmp_path / "same", same_turn))
    assert res_same.verdict == "fail"

    # With allow_same_turn=True, same-turn sequence passes
    chk_same_ok = CheckSpec(
        name="path_same",
        type="trajectory",
        layer="behavior",
        config={
            "ordered_pairs": [["lookup_order", "issue_refund"]],
            "allow_same_turn": True,
        },
    )
    assert check_trajectory(chk_same_ok, _ctx(tmp_path / "same_ok", same_turn)).verdict == "pass"


def test_tool_rules_need_a_trace(tmp_path: Path):
    ctx = _ctx(tmp_path, events=None)
    chk = CheckSpec(
        name="path",
        type="trajectory",
        layer="behavior",
        config={"required_tools": ["lookup_order"]},
    )
    res = check_trajectory(chk, ctx)
    assert res.verdict == "error"


def test_trajectory_budget_only_works_without_trace(tmp_path: Path):
    ctx = _ctx(tmp_path, events=None, cost=0.10, ms=2000)
    chk_pass = CheckSpec(
        name="budget_ok",
        type="trajectory",
        layer="behavior",
        config={"max_cost_usd": 0.20, "max_duration_ms": 3000},
    )
    assert check_trajectory(chk_pass, ctx).verdict == "pass"

    chk_fail = CheckSpec(
        name="budget_fail",
        type="trajectory",
        layer="behavior",
        config={"max_cost_usd": 0.05, "max_duration_ms": 1000},
    )
    res = check_trajectory(chk_fail, ctx)
    assert res.verdict == "fail"
    assert "cost_usd" in res.notes
    assert "duration_ms" in res.notes


def test_ordered_pairs_need_prior_success(tmp_path: Path):
    events = [
        {"type": "tool_call", "id": "1", "name": "lookup_order", "args": {"order_id": "A1"}, "turn": 1},
        {"type": "tool_result", "id": "1", "name": "lookup_order", "output": "err", "is_error": True, "turn": 1},
        {"type": "tool_call", "id": "2", "name": "issue_refund", "args": {"order_id": "A1"}, "turn": 2},
    ]
    chk = CheckSpec(
        name="path",
        type="trajectory",
        layer="behavior",
        config={
            "ordered_pairs": [["lookup_order", "issue_refund"]],
            "max_tool_errors": 0,
        },
    )
    res = check_trajectory(chk, _ctx(tmp_path, events))
    assert res.verdict == "fail"
    assert "without prior successful" in res.notes
    assert "tool_errors=1" in res.notes


def test_a_cut_off_trace_is_an_error_and_not_a_crash(tmp_path: Path):
    ctx = _ctx(tmp_path, events=[{"type": "tool_call", "id": "c1", "name": "lookup_order"}])
    with (ctx.run_dir / "trace.jsonl").open("a") as trace:
        trace.write('{"type": "tool_call", "id": "c2", "na')
    chk = CheckSpec(
        name="no_delete",
        type="trajectory",
        layer="behavior",
        config={"forbidden_tools": ["delete_order"]},
    )

    res = check_trajectory(chk, ctx)

    assert res.verdict == "error"
