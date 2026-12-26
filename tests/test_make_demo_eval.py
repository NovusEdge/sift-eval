"""scripts/make_demo_eval.py: the synthetic eval it writes is one sift reads as real."""

import importlib.util
import sys
from pathlib import Path

from sift_eval.metrics import build_report
from sift_eval.rounds import list_rounds
from sift_eval.store import discover_runs, load_suite

SCRIPT = Path(__file__).parent.parent / "scripts" / "make_demo_eval.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("make_demo_eval", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    # Its dataclasses look their module up by name.
    sys.modules["make_demo_eval"] = module
    spec.loader.exec_module(module)
    return module


def test_the_demo_eval_loads_and_reports_like_a_real_one(tmp_path):
    out = tmp_path / "demo"
    _load_script().generate(out, seed=7)

    suite = load_suite(out)
    assert suite.description.startswith("Synthetic demo data")
    runs, incomplete = discover_runs(suite.runs_dir, suite.name)
    assert incomplete == 0
    assert {run.agent["program"] for _, run in runs} == {"demo-agent"}
    assert {run.config_slug for _, run in runs} <= set(suite.configs)

    report = build_report(suite, suite.default_grader)
    configs = report["configs"]
    assert len(configs) == 5
    pass_rates = {c["suite_pass_rate"] for c in configs.values()}
    assert len(pass_rates) == 5
    costs = [c["cpst_usd"] for c in configs.values()]
    assert max(costs) > 4 * min(costs)
    assert all(c["counts"]["stale"] == 0 for c in configs.values())
    assert all(c["checks"]["no_network"].get("fail", 0) == 0 for c in configs.values())
    assert sum(c["checks"]["tests"].get("fail", 0) for c in configs.values()) > 0

    rounds = list_rounds(suite).rounds
    assert len(rounds) >= 4
    assert rounds[-1].why == "first version"
    assert all(t.verdict is not None for r in rounds for t in r.trials)
