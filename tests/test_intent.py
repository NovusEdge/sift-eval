from __future__ import annotations

import json
from pathlib import Path

import pytest
from small_eval import make_eval, save_trial
from test_decision_model import _start_stub_server

from sift_eval.cli import main
from sift_eval.grader import grade_suite
from sift_eval.intent import intent_for_task, intent_sections
from sift_eval.metrics import current_grader_hash
from sift_eval.runner import run_suite
from sift_eval.store import load_suite

INTENT = """# Intent

No new dependency.

## t1

The cause is fixed.

### Not enough

```
## t2
```

## Notes

For nobody.

## t2 ##

A test comes with it.
"""


def _judge(endpoint: str = "http://127.0.0.1:9", fields: str = '["output", "intent"]') -> str:
    return f"""name = "default"

[[checks]]
name = "judge"
type = "decision_model"
endpoint = "{endpoint}"
state_fields = {fields}
max_state_chars = 200

[[checks.questions]]
key = "q"
type = "boolean"
instructions = "Is it what was meant?"
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = make_eval(tmp_path / "orders", grader=_judge())
    (folder / "tasks" / "t2.toml").write_text('name = "t2"\nprompt = "p2"\n')
    (folder / "intent.md").write_text(INTENT)
    return folder


def test_a_task_gets_the_shared_text_and_its_own_section() -> None:
    first = intent_for_task(INTENT, "t1")
    # A `##` inside a code block starts no section.
    assert first == (
        "# Intent\n\nNo new dependency.\n\nThe cause is fixed.\n\n### Not enough\n\n```\n## t2\n```"
    )
    assert intent_for_task(INTENT, "t2") == (
        "# Intent\n\nNo new dependency.\n\nA test comes with it."
    )
    assert intent_for_task(INTENT, "t3") == "# Intent\n\nNo new dependency."
    assert intent_for_task("## t1\n\na\n\n## t1\n\nb\n", "t1") == "a\n\nb"
    assert intent_for_task("## t1\n\na\n", "t2") == ""


def test_the_parts_shown_on_screen_split_as_a_judge_reads_them() -> None:
    shared, sections = intent_sections(INTENT + "\n## t3\n\n## t1\n\nNever twice.\n")

    assert shared == "# Intent\n\nNo new dependency."
    # Empty sections are left out, and a name used twice keeps both texts in one place.
    assert list(sections) == ["t1", "Notes", "t2"]
    assert sections["t1"].startswith("The cause is fixed.")
    assert sections["t1"].endswith("```\n\nNever twice.")


def test_a_judge_is_shown_the_intent_first_and_whole(root: Path) -> None:
    srv, received = _start_stub_server(
        lambda *_: (200, {"answers": {"q": {"type": "noul", "noul": 0.9}}})
    )
    try:
        judge = _judge(f"http://127.0.0.1:{srv.server_address[1]}/v1/systemone")
        (root / "graders" / "default.toml").write_text(judge)
        # Too long for max_state_chars, so its middle is cut.
        save_trial(root, "20261225T100000Z-aaa111", output="long " * 200)
        [(_, grade)] = grade_suite(load_suite(root)).results
    finally:
        srv.shutdown()
        srv.server_close()
    assert grade.verdict == "pass"
    shown = received[0]["body"]["state"]
    assert shown.startswith("### Intent\n# Intent\n\nNo new dependency.\n\nThe cause is fixed.")
    assert "[truncated]" in shown


def test_only_the_grades_of_a_task_whose_intent_changed_go_stale(root: Path) -> None:
    def hashes() -> dict[str, str]:
        suite = load_suite(root)
        return {
            name: current_grader_hash(suite, suite.graders["default"], name, {})
            for name in suite.tasks
        }

    before = hashes()
    (root / "intent.md").write_text(INTENT.replace("A test comes", "Two tests come"))
    after = hashes()
    assert (after["t1"], after["t2"] != before["t2"]) == (before["t1"], True)

    # A judge that is not shown the intent does not depend on it.
    (root / "graders" / "default.toml").write_text(_judge(fields='["output"]'))
    unaware = hashes()
    (root / "intent.md").unlink()
    assert hashes() == unaware


def test_the_agent_under_test_is_not_told_the_intent(root: Path) -> None:
    given = []
    summary = run_suite(
        root, tasks=["t1"], n=1, target=lambda task, ctx: given.append([task, ctx.config]) or "ok"
    )
    saved = [path.read_text() for path in summary.runs[0][0].rglob("*") if path.is_file()]
    assert "The cause is fixed" not in json.dumps(given) + "".join(saved)


def test_a_judge_without_an_intent_to_show_is_an_error(root: Path, capsys) -> None:
    (root / "intent.md").write_text("## t2\n\nA test comes with it.\n")
    save_trial(root, "20261225T100000Z-aaa111")
    [(_, grade)] = grade_suite(load_suite(root)).results
    assert (grade.verdict, "no text for this task" in grade.checks[0].notes) == ("error", True)

    assert main(["validate", str(root), "--json"]) == 1
    [problem] = json.loads(capsys.readouterr().out)["problems"]
    assert "no text for t1," in problem["message"]


def test_validate_names_a_state_field_no_judge_is_shown(root: Path, capsys) -> None:
    (root / "graders" / "default.toml").write_text(_judge(fields='["output", "intents"]'))
    assert main(["validate", str(root), "--json"]) == 1
    problems = json.loads(capsys.readouterr().out)["problems"]
    [error] = [problem for problem in problems if problem["severity"] == "error"]
    assert "names intents" in error["message"]
