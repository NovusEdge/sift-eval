import json
from pathlib import Path

from sift_eval.adapters.trace_parsers import parse_agent_output
from sift_eval.checkers import CheckContext
from sift_eval.checkers.trajectory import check_trajectory
from sift_eval.models import SCHEMA_VERSION, CheckSpec, RunRecord, TaskSpec
from sift_eval.store import write_trace_jsonl


def _ctx(
    tmp_path: Path,
    events: list[dict] | None,
    *,
    cost: float = 0.02,
    ms: int = 500,
    cost_from: str | None = None,
) -> CheckContext:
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
        usage={
            "input_tokens": 100,
            "output_tokens": 20,
            "cost_usd": cost,
            **({"cost_from": cost_from} if cost_from else {}),
        },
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
    # An earlier Codex parser recorded one action twice, so a count is not shown.
    assert claim("many", {"max_tool_calls": 1}, [lookup, delete]) == ("fail", None)
    # A reported cost can be partial, and the rest could only add to it.
    assert claim("dear", {"max_cost_usd": 0.01}, [lookup], cost=0.5) == ("fail", [])
    # A cost worked out from the config's prices can be too high, so it shows nothing.
    priced = claim("priced", {"max_cost_usd": 0.01}, [lookup], cost=0.5, cost_from="prices")
    assert priced == ("fail", None)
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


# Trimmed from saved trials: long strings are cut and home paths replaced.
FIXTURES = Path(__file__).parent / "fixtures"


def _judge(tmp_path: Path, events: list[dict], config: dict) -> str:
    check = CheckSpec(name="path", type="trajectory", layer="behavior", config=config)
    return check_trajectory(check, _ctx(tmp_path, events)).verdict


def _calls(events: list[dict]) -> list[tuple[str, int]]:
    return [(e["name"], e["turn"]) for e in events if e["type"] == "tool_call"]


def test_claude_turns_are_model_replies(tmp_path: Path):
    raw = (FIXTURES / "claude_replies.jsonl").read_text(encoding="utf-8")

    _, events, _, _ = parse_agent_output("claude", raw)

    assert _calls(events) == [("Skill", 1), ("Bash", 1), ("Read", 2), ("Edit", 3), ("Bash", 3)]
    # Four replies, printed as seven rows.
    assert _judge(tmp_path / "turns", events, {"max_turns": 4}) == "pass"
    # Skill and the first Bash are one reply, so Bash could not have used Skill's result.
    parallel = {"ordered_pairs": [["Skill", "Bash"]]}
    assert _judge(tmp_path / "parallel", events, parallel) == "fail"
    assert _judge(tmp_path / "allowed", events, {**parallel, "allow_same_turn": True}) == "pass"
    assert _judge(tmp_path / "later", events, {"ordered_pairs": [["Read", "Edit"]]}) == "pass"


def test_codex_records_each_action_once_and_counts_replies(tmp_path: Path):
    raw = (FIXTURES / "codex_exec_wrappers.jsonl").read_text(encoding="utf-8")

    _, events, _, _ = parse_agent_output("codex", raw)

    # Three `exec` calls, the last holding a file change and a command: the model saw
    # neither result before it made both.
    assert _calls(events) == [
        ("command_execution", 1),
        ("command_execution", 2),
        ("file_change", 3),
        ("command_execution", 3),
    ]
    assert max(e.get("turn", 0) for e in events) == 4
    ordered = {"ordered_pairs": [["command_execution", "file_change"]]}
    assert _judge(tmp_path, events, {**ordered, "max_tool_calls": 4}) == "pass"


def test_a_codex_call_cut_off_by_the_time_limit_has_no_result():
    lines = (FIXTURES / "codex_exec_wrappers.jsonl").read_text(encoding="utf-8").split("\n")
    end = next(i for i, line in enumerate(lines) if '"id":"item_11"' in line)

    _, events, _, _ = parse_agent_output("codex", "\n".join(lines[: end + 1]))

    calls = [e for e in events if e["type"] == "tool_call"]
    answered = {e["id"] for e in events if e["type"] == "tool_result"}
    assert (calls[-1]["id"], calls[-1]["name"]) == ("item_11", "command_execution")
    assert "item_11" not in answered
    assert "exec" not in [call["name"] for call in calls]


def test_args_codex_did_not_print_leave_a_tool_args_rule_open(tmp_path: Path):
    lines = (FIXTURES / "codex_exec_wrappers.jsonl").read_text(encoding="utf-8").split("\n")
    # Without the command inside it, the first `exec` is the action itself.
    raw = "\n".join(line for line in lines if '"id":"item_6"' not in line)

    _, events, _, _ = parse_agent_output("codex", raw)

    assert _calls(events)[0] == ("exec", 1)
    rule = {"tool_args": [{"tool": "exec", "match": {"code": "ls"}}]}
    assert _judge(tmp_path / "any", events, rule) == "uncertain"
    every = {"tool_args": [{**rule["tool_args"][0], "all": True}]}
    assert _judge(tmp_path / "all", events, every) == "uncertain"
    # Another broken rule still fails the check.
    assert _judge(tmp_path / "also", events, {**rule, "forbidden_tools": ["exec"]}) == "fail"


def test_codex_calls_with_no_exec_around_them_share_a_reply_until_a_result():
    def item(kind: str, cid: str, **fields) -> str:
        body = {"id": cid, "type": "command_execution", "command": cid, **fields}
        return json.dumps({"type": f"item.{kind}", "item": body})

    raw = "\n".join(
        [
            item("started", "a"),
            item("started", "b"),
            item("completed", "a", exit_code=0),
            item("completed", "b", exit_code=0),
            item("started", "c"),
        ]
    )

    _, events, _, _ = parse_agent_output("codex", raw)

    assert [e["turn"] for e in events if e["type"] == "tool_call"] == [1, 1, 2]


def test_a_failed_codex_tool_call_with_no_output_is_a_tool_error(tmp_path: Path):
    item = {"id": "item_1", "type": "tool_call", "tool": "apply_patch", "status": "failed"}
    raw = json.dumps({"type": "item.completed", "item": item})

    _, events, _, _ = parse_agent_output("codex", raw)

    assert _judge(tmp_path, events, {"max_tool_errors": 0}) == "fail"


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
