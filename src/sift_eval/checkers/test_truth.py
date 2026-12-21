from __future__ import annotations

import os
import re
import shlex

from sift_eval.checkers import CheckContext
from sift_eval.models import CheckResult, CheckSpec
from sift_eval.proc import build_sandbox_argv, run_process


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


def _build_checker_env(ctx: CheckContext) -> dict[str, str]:
    env = dict(os.environ)
    if ctx.config_env:
        env.update(ctx.config_env)
    env["SIFT_RUN_DIR"] = str(ctx.run_dir)
    env["SIFT_TRIAL"] = ctx.run.trial_id
    if ctx.workspace is not None:
        env["SIFT_WORKSPACE"] = str(ctx.workspace)
    else:
        env.pop("SIFT_WORKSPACE", None)
    forward_keys = list(dict.fromkeys([*ctx.passthrough_env, *(ctx.config_env or {}).keys()]))
    if forward_keys:
        env["SIFT_PASSTHROUGH_ENV"] = ",".join(forward_keys)
    else:
        env.pop("SIFT_PASSTHROUGH_ENV", None)
    return env


def check_test_truth(check: CheckSpec, ctx: CheckContext) -> CheckResult:
    raw_fw = check.config.get("framework")
    framework = raw_fw.strip() if isinstance(raw_fw, str) else ""
    raw_cmd_val = check.config.get("cmd")
    cmd_str = raw_cmd_val.strip() if isinstance(raw_cmd_val, str) else ""
    if not framework or not cmd_str:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="test_truth requires both 'framework' and 'cmd'",
        )
    if ctx.workspace is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="test_truth requires a materialized workspace",
        )

    try:
        raw_cmd = shlex.split(cmd_str)
    except ValueError as exc:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Invalid test_truth cmd: {exc}",
        )
    if not raw_cmd:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes="test_truth requires both 'framework' and 'cmd'",
        )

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

    try:
        proc = run_process(
            argv,
            cwd=ctx.workspace,
            env=_build_checker_env(ctx),
            timeout_secs=check.timeout_secs,
        )
    except OSError as exc:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Failed to execute test_truth command: {exc}",
        )
    combined = proc.stdout + ("\n" + proc.stderr if proc.stderr else "")
    ctx.grade_artifacts_dir.mkdir(parents=True, exist_ok=True)
    log_path = ctx.grade_artifacts_dir / f"{check.name}.log"
    log_path.write_text(combined, encoding="utf-8")

    if proc.timed_out:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"test command timed out after {check.timeout_secs}s",
            metrics={"exit_code": proc.exit_code},
            details={"log": str(log_path)},
        )

    counts = parse_test_output(framework, combined)
    if counts is None:
        return CheckResult(
            name=check.name,
            type=check.type,
            layer=check.layer,
            verdict="error",
            notes=f"Could not parse {framework!r} summary from test output",
            metrics={"exit_code": proc.exit_code},
            details={"log": str(log_path)},
        )

    allow_skipped_raw = check.config.get("allow_skipped", 0)
    allow_skipped = 0 if allow_skipped_raw is False else int(allow_skipped_raw)
    allow_todo_raw = check.config.get("allow_todo", 0)
    allow_todo = 0 if allow_todo_raw is False else int(allow_todo_raw)
    min_passed = check.config.get("min_passed")

    reasons: list[str] = []
    if proc.exit_code != 0:
        reasons.append(f"exit_code={proc.exit_code}")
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

    total = counts["passed"] + counts["failed"] + counts["skipped"] + counts["todo"]
    quality = (counts["passed"] / total) if total > 0 else 0.0
    ok = not reasons
    if ok:
        score = quality
    elif proc.exit_code != 0 and counts["failed"] == 0:
        # Non-zero exit with 0 parsed test failures usually means a build/import/crash error.
        score = 0.0
    else:
        score = min(quality, 0.999999)

    metrics = {**counts, "exit_code": proc.exit_code}
    summary = (
        f"{counts['passed']} passed, {counts['failed']} failed, "
        f"{counts['skipped']} skipped, {counts['todo']} todo"
    )
    return CheckResult(
        name=check.name,
        type=check.type,
        layer=check.layer,
        verdict="pass" if ok else "fail",
        score=score,
        metrics=metrics,
        notes=summary if ok else f"{summary} ({'; '.join(reasons)})",
        details={"log": str(log_path), "reasons": reasons},
    )
