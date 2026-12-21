from __future__ import annotations

import os
import re
import shlex

from sift_eval.checkers import CheckContext
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.proc import build_sandbox_argv, run_process


def check_command(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    cmd_str = str(check.config.get("cmd", ""))
    if not cmd_str:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="command check missing 'cmd'",
        )
    cwd = ctx.workspace if (check.needs_workspace and ctx.workspace is not None) else ctx.run_dir
    if check.needs_workspace and ctx.workspace is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="command check has needs_workspace=true but no workspace is available",
        )

    raw_cmd = shlex.split(cmd_str)
    if ctx.sandbox is not None and check.needs_workspace and check.use_sandbox:
        assert ctx.workspace is not None
        argv = build_sandbox_argv(
            ctx.sandbox,
            mode="checker",
            workspace=ctx.workspace,
            run_dir=ctx.run_dir,
            cmd=raw_cmd,
        )
    else:
        argv = raw_cmd

    env = dict(os.environ)
    if ctx.config_env:
        env.update(ctx.config_env)
    env["SIFT_RUN_DIR"] = str(ctx.run_dir)
    env["SIFT_TRIAL"] = ctx.run.trial_id
    if ctx.workspace is not None:
        env["SIFT_WORKSPACE"] = str(ctx.workspace)
    forward_keys = list(dict.fromkeys([*ctx.passthrough_env, *(ctx.config_env or {}).keys()]))
    if forward_keys:
        env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)

    proc = run_process(argv, cwd=cwd, env=env, timeout_secs=check.timeout_secs)
    ctx.grade_artifacts_dir.mkdir(parents=True, exist_ok=True)
    log_path = ctx.grade_artifacts_dir / f"{check.name}.log"
    log_path.write_text(
        proc.stdout + ("\n--- STDERR ---\n" + proc.stderr if proc.stderr else ""),
        encoding="utf-8",
    )

    if proc.timed_out:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"command timed out after {check.timeout_secs}s",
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
