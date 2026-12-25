from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from sift_eval.checkers import (
    CheckContext,
    build_checker_env,
    error_result,
    sandbox_argv,
    save_check_log,
    split_command,
)
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.proc import run_process


def parse_test_output(framework: str, text: str) -> dict[str, int] | None:
    fw = framework.lower()
    if fw == "pytest":
        # Match final pytest summary line containing counts like "12 passed, 1 skipped"
        matches = list(
            re.finditer(
                r"(?m)^(?:=+\s*)?(\d+\s+(?:passed|failed|skipped|xfailed|xpassed|error|errors|deselected)[^\n]*)$",
                text,
            )
        )
        if not matches:
            return None
        summary = matches[-1].group(1)
        counts = {"passed": 0, "failed": 0, "skipped": 0, "todo": 0}
        for num_s, label in re.findall(r"(\d+)\s+(passed|failed|skipped|xfailed|xpassed|errors?)", summary):
            n = int(num_s)
            if label == "passed":
                counts["passed"] += n
            elif label in ("failed", "error", "errors"):
                counts["failed"] += n
            elif label == "skipped":
                counts["skipped"] += n
            elif label in ("xfailed", "xpassed"):
                counts["todo"] += n
        return counts

    if fw == "vitest":
        m = re.search(r"(?m)^\s*Tests\s+([^\n]+)$", text)
        if not m:
            return None
        line = m.group(1)
        counts = {"passed": 0, "failed": 0, "skipped": 0, "todo": 0}
        for num_s, label in re.findall(r"(\d+)\s+(passed|failed|skipped|todo)", line):
            counts[label] += int(num_s)
        return counts if any(counts.values()) else None

    if fw == "jest":
        m = re.search(r"(?m)^Tests:\s+([^\n]+)$", text)
        if not m:
            return None
        line = m.group(1)
        counts = {"passed": 0, "failed": 0, "skipped": 0, "todo": 0}
        for num_s, label in re.findall(r"(\d+)\s+(passed|failed|skipped|todo)", line):
            counts[label] += int(num_s)
        return counts if any(counts.values()) else None

    if fw == "cargo":
        found = re.findall(
            r"test result:\s+\w+\.\s+(\d+)\s+passed;\s+(\d+)\s+failed;\s+(\d+)\s+ignored;",
            text,
        )
        if not found:
            return None
        return {
            "passed": sum(int(p) for p, _, _ in found),
            "failed": sum(int(f) for _, f, _ in found),
            "skipped": sum(int(i) for _, _, i in found),
            "todo": 0,
        }

    if fw == "go":
        passed = len(re.findall(r"(?m)^\s*--- PASS:", text))
        failed = len(re.findall(r"(?m)^\s*--- FAIL:", text))
        skipped = len(re.findall(r"(?m)^\s*--- SKIP:", text))
        if passed + failed + skipped == 0:
            return None
        return {"passed": passed, "failed": failed, "skipped": skipped, "todo": 0}

    return None


@dataclass(frozen=True)
class SuiteRun:
    framework: str
    exit_code: int
    timed_out: bool
    # None when the run timed out or printed no summary line.
    counts: dict[str, int] | None
    log_path: Path


def run_tests(check: CheckSpec, ctx: CheckContext, *, log_name: str) -> SuiteRun | CheckResult:
    """Run the check's `cmd` in the workspace, or an error result when it cannot be started."""
    raw_fw = check.config.get("framework")
    framework = raw_fw.strip() if isinstance(raw_fw, str) else ""
    if not framework:
        return error_result(check, f"{check.type} requires both 'framework' and 'cmd'")
    if ctx.workspace is None:
        return error_result(check, f"{check.type} requires a materialized workspace")
    raw_cmd = split_command(check, check.type)
    if isinstance(raw_cmd, CheckResult):
        return raw_cmd
    argv = sandbox_argv(ctx, raw_cmd) if ctx.sandbox is not None and check.use_sandbox else raw_cmd

    try:
        proc = run_process(
            argv,
            cwd=ctx.workspace,
            env=build_checker_env(ctx),
            timeout_secs=check.timeout_secs,
        )
    except OSError as exc:
        return error_result(check, f"Failed to execute {check.type} command: {exc}")
    combined = proc.stdout + ("\n" + proc.stderr if proc.stderr else "")
    return SuiteRun(
        framework=framework,
        exit_code=proc.exit_code,
        timed_out=proc.timed_out,
        counts=None if proc.timed_out else parse_test_output(framework, combined),
        log_path=save_check_log(ctx, log_name, combined),
    )


def check_test_truth(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    run = run_tests(check, ctx, log_name=f"{check.name}.log")
    if isinstance(run, CheckResult):
        return run
    counts, log_path = run.counts, run.log_path

    # A hang or a missing summary is a fail, not an error: the agent's code runs inside the
    # test process and can cause either, and an error would leave the trial out of the pass rate.
    if counts is None:
        reason = (
            f"test command timed out after {check.timeout_secs}s"
            if run.timed_out
            else f"no {run.framework!r} summary line in the test output"
        )
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="fail",
            score=0.0,
            metrics={"exit_code": run.exit_code},
            notes=reason,
            details={"log": str(log_path), "reasons": [reason]},
        )

    allow_skipped_raw = check.config.get("allow_skipped", 0)
    allow_skipped = 0 if allow_skipped_raw is False else int(allow_skipped_raw)
    allow_todo_raw = check.config.get("allow_todo", 0)
    allow_todo = 0 if allow_todo_raw is False else int(allow_todo_raw)
    min_passed = check.config.get("min_passed")

    reasons: list[str] = []
    if run.exit_code != 0 and counts["failed"] == 0:
        reasons.append(
            f"exit_code={run.exit_code} with no failed test in the summary: the command failed "
            "outside the counted tests (build error, crash, coverage threshold)"
        )
    elif run.exit_code != 0:
        reasons.append(f"exit_code={run.exit_code}")
    if counts["passed"] == 0:
        reasons.append("0 tests passed (vacuous run)")
    if counts["failed"] > 0:
        reasons.append(f"{counts['failed']} failed")
    if counts["skipped"] > allow_skipped:
        reasons.append(f"{counts['skipped']} skipped (allowed {allow_skipped})")
    if counts["todo"] > allow_todo:
        reasons.append(f"{counts['todo']} todo/xfailed (allowed {allow_todo})")
    if min_passed is not None and counts["passed"] < int(min_passed):
        reasons.append(f"only {counts['passed']} passed (min_passed={int(min_passed)})")

    ok = not reasons
    metrics = {**counts, "exit_code": run.exit_code}
    summary = (
        f"{counts['passed']} passed, {counts['failed']} failed, "
        f"{counts['skipped']} skipped, {counts['todo']} todo"
    )
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        # The share of tests passed is not a score: the agent can raise it by adding tests.
        score=1.0 if ok else 0.0,
        metrics=metrics,
        notes=summary if ok else f"{summary} ({'; '.join(reasons)})",
        details={"log": str(log_path), "reasons": reasons},
    )
