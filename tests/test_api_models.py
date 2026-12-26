from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter
from small_eval import make_eval, save_trial
from test_serve import _request, _running_server

from sift_eval import api_models as models
from sift_eval.grader import grade_suite
from sift_eval.store import atomic_write_json, load_suite

AT = "2026-12-25T10:00:01Z"
TRACE = [
    {"type": "message", "role": "assistant", "content": "half a pair: \ud83d", "turn": 1, "at": AT},
    {
        "type": "tool_call",
        "id": "c1",
        "name": "Bash",
        "args": {"command": "ls"},
        "turn": 1,
        "at": AT,
    },
    {
        "type": "tool_result",
        "id": "c1",
        "name": "Bash",
        "output": "a.py",
        "turn": 1,
        "at": AT,
        "ms": 12,
        "exit_code": 1,
    },
    {"type": "usage", "input_tokens": 10, "output_tokens": 2},
    {"type": "unknown_item", "id": "u1", "turn": 1, "item": {"type": "something_new"}},
]
DIFF = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-old\n+new\n"


def _eval_with_every_kind_of_answer(folder: Path) -> tuple[Path, str]:
    """Two graded trials of one batch, one of them reviewed, and one without a grade."""
    root = make_eval(folder)
    (root / "decisions").mkdir()
    (root / "decisions" / "default.toml").write_text(
        '[[decisions]]\nbehaviour = "file:a.py"\ncheck = "says_ok"\n', encoding="utf-8"
    )
    reviewed = save_trial(root, "20261225T100000Z-aaa111", trace=TRACE, diff=DIFF)
    failed = save_trial(root, "20261225T110000Z-bbb222", output="no", trace=TRACE)
    for trial_dir in (reviewed, failed):
        run = json.loads((trial_dir / "run.json").read_text(encoding="utf-8"))
        run["batch_id"] = "batch-1"
        # A runner can put keys of its own into the agent's record.
        run["agent"] = {"program": "claude", "model": "m", "session": "s1"}
        if trial_dir == reviewed:
            run["workspace"] = {"has_diff": True, "changed_files": {"modified": ["a.py"]}}
        atomic_write_json(trial_dir / "run.json", run)
    grade_suite(load_suite(root))
    save_trial(root, "20261225T120000Z-ccc333", status="agent_error")
    atomic_write_json(
        reviewed / "grades" / "_human" / "alice.json",
        {
            "reviewer": "alice",
            "verdict": "fail",
            "notes": "",
            "annotated_at": "2026-12-25T13:00:00Z",
        },
    )
    return root, reviewed.name


def _checked(addr: tuple[str, int], path: str, model: type, **request: Any) -> dict[str, Any]:
    """The answer, after its model accepted it. A model refuses a field it lacks, and
    strict mode refuses a value of another type."""
    _, _, raw = _request(addr, path, **request)
    answer = json.loads(raw)
    TypeAdapter(model).validate_python(answer, strict=True)
    return answer


def test_every_route_answers_what_its_model_describes(tmp_path: Path) -> None:
    root, trial_id = _eval_with_every_kind_of_answer(tmp_path / "orders")
    base = "/api/evals/orders"
    tool = urllib.parse.quote("tool:Bash")
    routes: dict[str, type] = {
        f"{base}/definition": models.EvalDefinition,
        f"{base}/trials": models.TrialList,
        f"{base}/undecided?decided=1": models.UndecidedReport,
        f"{base}/undecided/evidence?task=t1&behaviour={tool}": models.BehaviourEvidence,
        f"{base}/undecided/evidence?task=t1&behaviour=file:a.py": models.BehaviourEvidence,
        f"{base}/decisions": models.DecisionList,
    }
    decision = {"behaviour": "tool:Bash", "ignored": True}

    with _running_server(root) as addr:
        for path, model in routes.items():
            _checked(addr, path, model)

        # The parts of an answer that only some evals have were there to be checked.
        (entry,) = _checked(addr, "/api/evals", models.EvalList)["evals"]
        assert entry["lead"]["batch_pass_rates"] and entry["worst_task"]
        summary = _checked(addr, f"{base}/summary", models.Summary)
        assert summary["human_review"]["trials"][0]["outcome"] == "disagree"
        undecided = _checked(addr, f"{base}/undecided/grades?decided=1", models.UndecidedReport)
        assert [row["behaviour"] for row in undecided["tasks"]["t1"]["decided"]] == ["file:a.py"]
        detail = _checked(addr, f"{base}/trial/t1/default/{trial_id}", models.TrialDetail)
        assert [event["type"] for event in detail["trace"]] == [event["type"] for event in TRACE]

        post = {"method": "POST", "body": decision}
        _checked(addr, f"{base}/decisions/coverage", models.DecisionCoverage, **post)
        _checked(addr, f"{base}/decisions", models.Decision, **post)
        _checked(addr, f"{base}/decisions/remove", models.Removed, **post)
        _checked(
            addr,
            f"{base}/trial/t1/default/{trial_id}/annotate",
            models.HumanAnnotation,
            method="POST",
            body={"reviewer": "bob", "verdict": "pass"},
        )
        _checked(
            addr,
            f"{base}/settings",
            models.Saved,
            method="PUT",
            body={},
            headers={"If-Match": _request(addr, f"{base}/settings")[1]["ETag"]},
        )
        _checked(
            addr,
            f"{base}/canvas",
            models.Saved,
            method="PUT",
            body={"version": 1, "cards": [], "links": []},
            headers={"If-Match": _request(addr, f"{base}/canvas")[1]["ETag"]},
        )
        _checked(addr, "/api/nope", models.ErrorAnswer)
