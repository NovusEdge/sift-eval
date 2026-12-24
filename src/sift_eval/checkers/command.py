from __future__ import annotations

import re

from sift_eval.checkers import (
    CheckContext,
    build_checker_env,
    error_result,
    prepared_command,
    what_the_sandbox_lacks,
)
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.proc import run_process


def check_command(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    with prepared_command(check, ctx, "command") as prepared:
        if isinstance(prepared, CheckResult):
            return prepared
        argv, cwd = prepared
        try:
            proc = run_process(
                argv, cwd=cwd, env=build_checker_env(ctx), timeout_secs=check.timeout_secs
            )
        except OSError as exc:
            return error_result(check, f"Failed to execute command check: {exc}")
    lacking = what_the_sandbox_lacks(check, ctx, proc.exit_code, proc.stderr)
    if lacking is not None:
        return error_result(check, lacking)
    ctx.grade_artifacts_dir.mkdir(parents=True, exist_ok=True)
    log_path = ctx.grade_artifacts_dir / f"{check.name}.log"
    log_path.write_text(
        proc.stdout + ("\n--- STDERR ---\n" + proc.stderr if proc.stderr else ""),
        encoding="utf-8",
    )

    if proc.timed_out:
        return error_result(
            check,
            f"command timed out after {check.timeout_secs}s",
            metrics={"exit_code": proc.exit_code, "duration_ms": proc.duration_ms},
            details={"log": str(log_path)},
        )

    expect_exit = int(check.config.get("expect_exit", 0))
    reasons: list[str] = []
    if proc.exit_code != expect_exit:
        reasons.append(f"exit_code={proc.exit_code} (expected {expect_exit})")

    stdout_contains = check.config.get("stdout_contains")
    if stdout_contains is not None and str(stdout_contains) not in proc.stdout:
        reasons.append(f"stdout missing {stdout_contains!r}")

    stdout_regex = check.config.get("stdout_regex")
    if stdout_regex is not None and not re.search(str(stdout_regex), proc.stdout):
        reasons.append(f"stdout did not match regex {stdout_regex!r}")

    stderr_not_contains = check.config.get("stderr_not_contains")
    if stderr_not_contains is not None and str(stderr_not_contains) in proc.stderr:
        reasons.append(f"stderr contained forbidden {stderr_not_contains!r}")

    ok = not reasons
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=1.0 if ok else 0.0,
        metrics={"exit_code": proc.exit_code, "duration_ms": proc.duration_ms},
        notes="ok" if ok else "; ".join(reasons),
        details={"log": str(log_path), "reasons": reasons},
    )
