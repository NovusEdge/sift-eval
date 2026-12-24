#!/usr/bin/env python3
"""Fails if the Blood trajectory port and sift's Python checker disagree.

    compare.py CONFIG_JSON TRACE_JSONL DURATION_MS [COST_USD]
    compare.py --fuzz COUNT [SEED]

Run from this directory after `blood build trajectory.main -o ./trajectory --release`.
A case the port refuses as out of its domain (exit 3) is skipped, not compared.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from sift_eval.checkers.trajectory import check_trajectory  # noqa: E402
from sift_eval.models import CheckSpec  # noqa: E402

OUT_OF_DOMAIN = 3
LIMIT_REASONS = {
    "max_tool_calls": "tool_calls=",
    "max_turns": "turns=",
    "max_tool_errors": "tool_errors=",
    "max_cost_usd": "cost_usd=",
    "max_duration_ms": "duration_ms=",
}


def python_result(config: dict[str, Any], trace: Path, duration_ms: int, cost: float | None):
    with tempfile.TemporaryDirectory() as run_dir:
        if trace.is_file():
            (Path(run_dir) / "trace.jsonl").write_bytes(trace.read_bytes())
        usage = None if cost is None else {"cost_usd": cost}
        ctx = SimpleNamespace(
            run_dir=Path(run_dir), run=SimpleNamespace(usage=usage, duration_ms=duration_ms)
        )
        check = CheckSpec(name="trajectory", type="trajectory", layer="process", config=config)
        return check_trajectory(check, ctx)  # type: ignore[arg-type]


def reason_matches(blood_reason: dict[str, str], python_reason: str) -> bool:
    kind, tool, prior = blood_reason["kind"], blood_reason["tool"], blood_reason["prior"]
    if kind in LIMIT_REASONS:
        return python_reason.startswith(LIMIT_REASONS[kind])
    if kind in ("args_not_all", "args_none"):
        opening = {"args_not_all": f"not all {tool!r} calls ", "args_none": f"no {tool!r} call "}
        return python_reason.startswith(opening[kind] + "matched args ")
    if kind == "args_unrecorded":
        return python_reason.startswith(f"args of a {tool!r} call were not recorded, cannot match ")
    return python_reason == {
        "missing_required": f"missing required tool {tool!r}",
        "called_forbidden": f"called forbidden tool {tool!r}",
        "needs_prior": f"tool {tool!r} called without prior successful {prior!r}",
        "args_uncalled": f"tool_args rule for {tool!r} had 0 invocations",
    }[kind]


def differences(blood: dict[str, Any], python) -> list[str]:
    if blood["verdict"] != python.verdict:
        return [f"verdict: blood {blood['verdict']}, python {python.verdict}"]
    if python.verdict == "error":
        return []
    found = []
    python_reasons = python.details["reasons"]
    if len(blood["reasons"]) != len(python_reasons) or not all(
        map(reason_matches, blood["reasons"], python_reasons)
    ):
        found.append(f"reasons: blood {blood['reasons']}, python {python_reasons}")
    pairs = {
        "tool_calls": python.metrics["tool_calls"],
        "turns": python.metrics["turns"],
        "tool_errors": python.metrics["tool_errors"],
        "tools_called": python.details["tools_called"],
        "claimed": python.assumptions is not None,
    }
    for key, python_value in pairs.items():
        if blood[key] != python_value:
            found.append(f"{key}: blood {blood[key]}, python {python_value}")
    return found


def compare(config_path: Path, trace: Path, duration_ms: int, cost: float | None) -> list[str] | None:
    """The differences found, or None when the port refused the case as out of its domain."""
    command = [str(HERE / "trajectory"), str(config_path), str(trace), str(duration_ms)]
    if cost is not None:
        command.append(repr(cost))
    blood = subprocess.run(command, capture_output=True, text=True, check=False)
    if blood.returncode == OUT_OF_DOMAIN:
        return None
    if blood.returncode != 0:
        return [f"blood exited {blood.returncode}: {blood.stderr.strip()}"]
    config = json.loads(config_path.read_text(encoding="utf-8"))
    return differences(json.loads(blood.stdout), python_result(config, trace, duration_ms, cost))


TOOLS = ["read", "edit", "bash", "rm"]
# 2**53 + 1 is the first integer a float cannot hold, and Python still tells the two apart.
ARGS = [
    {},
    {"path": "a.py"},
    {"path": "a.py", "n": 1},
    {"n": 1.0, "deep": {"k": [1, True]}},
    {"n": 2**53 + 1},
    {"n": float(2**53)},
    None,
]


def random_trace(rng: random.Random) -> str:
    lines = []
    turn = 0
    for call_id in range(rng.randint(0, 8)):
        # Turns can go down: a trace is in the order the program printed it.
        turn += rng.randint(-1, 2)
        call: dict[str, Any] = {"type": "tool_call", "name": rng.choice(TOOLS), "turn": turn}
        if rng.random() < 0.2:
            call["args_recorded"] = rng.random() < 0.3
        if rng.random() < 0.9:
            call["id"] = rng.choice([str(call_id), call_id])
        if rng.random() < 0.7:
            call["args"] = rng.choice(ARGS)
        lines.append(json.dumps(call))
        if rng.random() < 0.8:
            result = {"type": "tool_result", "id": str(call_id), "turn": turn}
            if rng.random() < 0.6:
                result["is_error"] = rng.random() < 0.4
            lines.append(json.dumps(result))
        if rng.random() < 0.2:
            lines.append(json.dumps({"type": "message", "turn": turn + rng.randint(0, 1)}))
    if rng.random() < 0.1:
        lines.append(rng.choice(['{"type":"tool_ca', "[1, 2]", "", "   "]))
    return "\n".join(lines) + rng.choice(["", "\n"])


def random_config(rng: random.Random) -> dict[str, Any]:
    makers = {
        "required_tools": lambda: rng.sample(TOOLS, rng.randint(0, 2)),
        "forbidden_tools": lambda: rng.sample(TOOLS, rng.randint(0, 2)),
        "ordered_pairs": lambda: [
            rng.choice([rng.sample(TOOLS, 2), [rng.choice(TOOLS)] * 2, ["read"]])
            for _ in range(rng.randint(0, 2))
        ],
        "allow_same_turn": lambda: rng.random() < 0.5,
        "tool_args": lambda: [
            {
                "tool": rng.choice(TOOLS),
                **({"match": rng.choice(ARGS[:-1] + [{"n": True}])} if rng.random() < 0.8 else {}),
                **({"all": rng.random() < 0.5} if rng.random() < 0.5 else {}),
            }
            for _ in range(rng.randint(0, 2))
        ],
        "max_tool_calls": lambda: rng.randint(0, 8),
        "max_turns": lambda: rng.randint(0, 8),
        "max_tool_errors": lambda: rng.randint(0, 3),
        "max_cost_usd": lambda: rng.choice([0.5, 1, 2.5]),
        "max_duration_ms": lambda: rng.randint(0, 2000),
    }
    return {key: makers[key]() for key in rng.sample(list(makers), rng.randint(0, 4))}


def fuzz(count: int, seed: int) -> int:
    rng = random.Random(seed)
    skipped = 0
    with tempfile.TemporaryDirectory() as case_dir:
        config_path, trace = Path(case_dir) / "config.json", Path(case_dir) / "trace.jsonl"
        for case in range(count):
            config_path.write_text(json.dumps(random_config(rng)), encoding="utf-8")
            trace.unlink(missing_ok=True)
            if rng.random() < 0.95:
                trace.write_text(random_trace(rng), encoding="utf-8")
            duration_ms = rng.randint(0, 2000)
            cost = rng.choice([None, 0.25, 1.0, 3.0])
            found = compare(config_path, trace, duration_ms, cost)
            if found is None:
                skipped += 1
            elif found:
                print(f"DISAGREE on case {case} of seed {seed} (duration_ms={duration_ms}, cost={cost})")
                print("config:", config_path.read_text(encoding="utf-8"))
                print("trace:", trace.read_text(encoding="utf-8") if trace.is_file() else "<missing>")
                print(*found, sep="\n")
                return 1
    print(f"agree: {count - skipped} cases, {skipped} skipped as out of domain")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) in (2, 3) and argv[0] == "--fuzz":
        return fuzz(int(argv[1]), int(argv[2]) if len(argv) == 3 else 0)
    if len(argv) not in (3, 4):
        print(__doc__, file=sys.stderr)
        return 2
    cost = float(argv[3]) if len(argv) == 4 else None
    found = compare(Path(argv[0]), Path(argv[1]), int(argv[2]), cost)
    if found is None:
        print("skipped: out of the port's domain")
        return 0
    if found:
        print("DISAGREE", *found, sep="\n")
        return 1
    print("agree")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
