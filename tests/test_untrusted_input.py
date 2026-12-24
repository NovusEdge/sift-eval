"""Generated input for what sift reads but did not write: an agent program's output, and
the files a runner, or the agent itself, leaves in a trial folder.

Each crash these find used to wait for a reviewer: `"env_kept_out": null` in agent.json
ended `sift run`, and a 401-digit price ended it with a traceback.
"""

from __future__ import annotations

import copy
import json
import math
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from sift_eval import run_suite
from sift_eval.adapters.trace_parsers import KNOWN_PARSERS, parse_agent_output
from sift_eval.grader import grade_suite
from sift_eval.metrics import build_report
from sift_eval.store import load_suite

_FIXTURES = Path(__file__).parent / "fixtures"

# What json.loads can return, NaN and an integer too large for a float included.
_ANY_JSON = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(min_value=-(10**400), max_value=10**400)
    | st.floats()
    | st.text(max_size=20),
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=8), inner, max_size=3),
    max_leaves=8,
)


def _rows_a_program_printed(parser: str) -> list[dict[str, Any]]:
    rows = []
    for fixture in sorted(_FIXTURES.glob(f"{parser}_*.jsonl")):
        # Not splitlines(): it also breaks at U+2028, which JSON allows inside a string.
        for line in fixture.read_text(encoding="utf-8").split("\n"):
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _places_in(value: Any) -> list[tuple[Any, Any]]:
    """Each (container, key) below `value`, so that one of them can be replaced."""
    if isinstance(value, dict):
        children = list(value.items())
    elif isinstance(value, list):
        children = list(enumerate(value))
    else:
        return []
    places = [(value, key) for key, _ in children]
    for _, child in children:
        places.extend(_places_in(child))
    return places


@st.composite
def _a_real_row_with_one_value_replaced(draw, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Arbitrary JSON alone never gets past a parser's first `type` test. A real row with
    one value swapped reaches the code that reads the fields."""
    row = copy.deepcopy(draw(st.sampled_from(rows)))
    container, key = draw(st.sampled_from(_places_in(row)))
    container[key] = draw(_ANY_JSON)
    return row


@pytest.mark.parametrize("parser", KNOWN_PARSERS)
@given(data=st.data())
@settings(max_examples=150, deadline=None)
def test_a_parser_reads_any_output_without_ending_the_run(parser: str, data):
    rows = _rows_a_program_printed(parser)
    printed = data.draw(
        st.lists(st.sampled_from(rows) | _a_real_row_with_one_value_replaced(rows), min_size=1, max_size=6)
    )
    output = "\n".join(json.dumps(row) for row in printed)

    _, events, usage, _ = parse_agent_output(parser, output)

    # Sift writes both to the trial folder as JSON.
    json.dumps(events)
    json.dumps(usage)


_KEYS_SIFT_READS = {
    "agent.json": ["program", "version", "model", "settings", "env_kept_out", "session_id"],
    "usage.json": [
        "input_tokens",
        "output_tokens",
        "cache_read_tokens",
        "cache_write_tokens",
        "cost_usd",
    ],
}


def _a_file_left_in_the_trial_folder(name: str) -> st.SearchStrategy[Any]:
    known_keys = st.dictionaries(st.sampled_from(_KEYS_SIFT_READS[name]), _ANY_JSON, max_size=6)
    return known_keys | _ANY_JSON


@given(
    agent=_a_file_left_in_the_trial_folder("agent.json"),
    usage=_a_file_left_in_the_trial_folder("usage.json"),
)
# Found by this test on 2026-12-24: each ended `sift run` or the report with OverflowError.
@example(agent={}, usage={"input_tokens": 10**400})
@example(agent={}, usage={"cost_usd": 10**400})
@settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
def test_a_trial_is_saved_graded_and_reported_whatever_its_folder_holds(agent, usage):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        suite = root / "evals"
        for part in ("tasks", "configs", "graders", "left"):
            (suite / part).mkdir(parents=True)
        (suite / "left" / "agent.json").write_text(json.dumps(agent), encoding="utf-8")
        (suite / "left" / "usage.json").write_text(json.dumps(usage), encoding="utf-8")
        runner = suite / "run.py"
        runner.write_text(
            f"#!{sys.executable}\n"
            "import os, pathlib, shutil\n"
            "left = pathlib.Path(__file__).parent / 'left'\n"
            "for name in ('agent.json', 'usage.json'):\n"
            "    shutil.copy(left / name, pathlib.Path(os.environ['SIFT_RUN_DIR'], name))\n"
            "print('done')\n",
            encoding="utf-8",
        )
        runner.chmod(runner.stat().st_mode | stat.S_IEXEC)
        (suite / "eval.toml").write_text(
            'name = "demo"\ndefault_config = "default"\ndefault_grader = "default"\n'
        )
        (suite / "tasks" / "t1.toml").write_text('name = "t1"\nprompt = "p"\n')
        (suite / "configs" / "default.toml").write_text(
            'name = "default"\nrunner = "../run.py"\ntrace_parser = "none"\n'
            "[prices]\ninput = 2.0\noutput = 10.0\n"
        )
        (suite / "graders" / "default.toml").write_text(
            'name = "default"\n[[checks]]\nname = "out"\ntype = "output"\ncontains = "done"\n'
        )

        (_, saved), = run_suite(suite, tasks=["t1"], n=1).runs
        grade_suite(load_suite(suite))
        report = build_report(load_suite(suite), "default")

        cost = (saved.usage or {}).get("cost_usd")
        if (saved.usage or {}).get("cost_from") == "prices":
            assert math.isfinite(cost) and cost >= 0
        cpst = report["configs"]["default"]["cpst_usd"]
        assert cpst is None or isinstance(cpst, float)
