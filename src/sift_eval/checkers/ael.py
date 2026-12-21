from __future__ import annotations

import json
import os
from typing import Any

from sift_eval.checkers import CheckContext
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.proc import build_sandbox_argv, run_process


def check_ael(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    """Run `ael check --no-daemon --json` against the workspace and parse structured diagnostics."""
    if ctx.workspace is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="ael check requires a materialized workspace",
        )

    binary = str(check.config.get("binary", "ael")).strip() or "ael"
    raw_cmd = [binary, "check", "--no-daemon", "--json"]
    if bool(check.config.get("strict", False)):
        raw_cmd.append("--strict")
    if bool(check.config.get("incremental", False)):
        raw_cmd.append("--incremental")
    base = check.config.get("base")
    if isinstance(base, str) and base.strip():
        raw_cmd.extend(["--base", base.strip()])

    if ctx.sandbox is not None and check.use_sandbox:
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
    env["AEL_NO_DAEMON"] = "1"
    env["SIFT_RUN_DIR"] = str(ctx.run_dir)
    env["SIFT_TRIAL"] = ctx.run.trial_id
    env["SIFT_WORKSPACE"] = str(ctx.workspace)
    forward_keys = list(
        dict.fromkeys([*ctx.passthrough_env, *(ctx.config_env or {}).keys(), "AEL_NO_DAEMON"])
    )
    env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)

    try:
        proc = run_process(argv, cwd=ctx.workspace, env=env, timeout_secs=check.timeout_secs)
    except OSError as exc:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Failed to execute ael: {exc}",
        )

    ctx.grade_artifacts_dir.mkdir(parents=True, exist_ok=True)
    log_path = ctx.grade_artifacts_dir / f"{check.name}.json"
    log_path.write_text(
        proc.stdout if proc.stdout.strip() else proc.stderr,
        encoding="utf-8",
    )

    if proc.timed_out:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"ael check timed out after {check.timeout_secs}s",
            metrics={"exit_code": proc.exit_code, "duration_ms": proc.duration_ms},
            details={"artifact": str(log_path)},
        )

    # Exit 2 (usage / missing spec) and 70 (internal tool/IO failure) are always harness errors.
    if proc.exit_code in (2, 70):
        err_msg = (proc.stderr or proc.stdout).strip().splitlines()[0:1]
        detail = err_msg[0] if err_msg else f"exit_code={proc.exit_code}"
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"ael tool error (exit {proc.exit_code}): {detail}",
            metrics={"exit_code": proc.exit_code, "duration_ms": proc.duration_ms},
            details={"artifact": str(log_path)},
        )

    try:
        data: Any = json.loads(proc.stdout)
    except (json.JSONDecodeError, ValueError):
        # Missing/uninitialized `.ael/` prints an error on stderr and exits 1 with empty stdout.
        err_line = (proc.stderr or proc.stdout).strip().splitlines()[0:1]
        detail = err_line[0] if err_line else "non-JSON output"
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"ael check did not return JSON report (exit {proc.exit_code}): {detail}",
            metrics={"exit_code": proc.exit_code, "duration_ms": proc.duration_ms},
            details={"artifact": str(log_path)},
        )

    if not isinstance(data, dict):
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="ael check returned non-object JSON",
            metrics={"exit_code": proc.exit_code, "duration_ms": proc.duration_ms},
            details={"artifact": str(log_path)},
        )

    raw_diags = data.get("diagnostics")
    diags: list[dict[str, Any]] = (
        [d for d in raw_diags if isinstance(d, dict)] if isinstance(raw_diags, list) else []
    )
    errors = [d for d in diags if d.get("severity") == "error"]
    warnings = [d for d in diags if d.get("severity") == "warning"]
    readonly_hits = [d for d in diags if d.get("rule") == "spec/readonly"]
    rules = sorted({str(d.get("rule", "")) for d in diags if d.get("rule")})

    metrics: dict[str, Any] = {
        "exit_code": proc.exit_code,
        "duration_ms": proc.duration_ms,
        "diagnostics_total": len(diags),
        "errors": len(errors),
        "warnings": len(warnings),
        "spec_readonly_violations": len(readonly_hits),
    }
    for k in ("entities", "resolved_verifiers", "total_verifiers"):
        if isinstance(data.get(k), int):
            metrics[k] = data[k]

    details: dict[str, Any] = {
        "artifact": str(log_path),
        "rules": rules,
        "spec_readonly_tamper": proc.exit_code == 3 or bool(readonly_hits),
    }

    if proc.exit_code == 0:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="pass",
            score=1.0,
            metrics=metrics,
            notes=f"ael check clean ({len(warnings)} warnings)" if warnings else "ael check clean",
            details=details,
        )

    if proc.exit_code == 3:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="fail",
            score=0.0,
            metrics=metrics,
            notes=f"ael spec/readonly violation: .ael/ modified ({len(readonly_hits)} hit(s))",
            details=details,
        )

    if proc.exit_code == 1:
        rule_preview = ", ".join(rules[:5])
        suffix = f" [{rule_preview}]" if rule_preview else ""
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="fail",
            score=0.0,
            metrics=metrics,
            notes=f"ael check failed: {len(errors)} error(s), {len(warnings)} warning(s){suffix}",
            details=details,
        )

    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="error",
        notes=f"ael check exited unexpectedly with code {proc.exit_code}",
        metrics=metrics,
        details=details,
    )
