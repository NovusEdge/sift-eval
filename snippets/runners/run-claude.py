#!/usr/bin/env python3
"""Portable sift runner for Claude Code CLI (cross-OS).

WARNING: bypassPermissions grants full shell and file access on the host.
Pair with a sandbox wrapper (e.g. snippets/sandboxes/docker.py) for untrusted repos,
or override SIFT_CLAUDE_PERMISSION_MODE / SIFT_CLAUDE_ALLOWED_TOOLS.
Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

EX_TEMPFAIL = 75
TRANSIENT_RE = re.compile(
    r"((HTTP[/ ]+(1\.[01] )?|status[_ ]?(code)?[ :=]+|error[_ ]?(code)?[ :=]+)"
    r"(401|403|429|502|503)\b|rate[_ -]?limit|too many requests|overloaded_error|"
    r"invalid[_ -]?api[_ -]?key|authentication[_ -]?error|unauthorized|"
    r"oauth.{0,20}(expired|invalid|failed)|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|"
    r"could not resolve host)",
    re.IGNORECASE,
)


def _extract_terminal_errors(stdout: str) -> str:
    last_result: dict | None = None
    top_errors: list[dict] = []
    for line in stdout.splitlines():
        s = line.strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except (ValueError, RecursionError):
            continue
        if not isinstance(obj, dict):
            continue
        t = obj.get("type")
        if t == "result":
            last_result = obj
        elif t == "error":
            top_errors.append(obj)
    out: list[str] = []
    if isinstance(last_result, dict) and last_result.get("is_error"):
        for k in ("result", "error", "errors", "subtype", "message"):
            if last_result.get(k) is not None:
                out.append(json.dumps(last_result[k]))
    for err in top_errors:
        for k in ("error", "message"):
            if err.get(k) is not None:
                out.append(json.dumps(err[k]))
    return "\n".join(out)


def _write_agent_json(program: str, binary: str) -> None:
    """Tell sift which agent program and version ran, through agent.json in the run directory."""
    run_dir = os.environ.get("SIFT_RUN_DIR")
    if not run_dir:
        return
    version = None
    try:
        # stdin is closed so a CLI that reads it cannot hang here.
        res = subprocess.run(
            [binary, "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            version = res.stdout.strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        with open(os.path.join(run_dir, "agent.json"), "w", encoding="utf-8") as fh:
            json.dump({"program": program, "version": version}, fh)
    except OSError:
        pass


def main() -> int:
    prompt = os.environ.get("SIFT_PROMPT")
    if prompt is None:
        print("SIFT_PROMPT is not set", file=sys.stderr)
        return 2

    claude_bin = shutil.which("claude")
    if not claude_bin:
        print("claude not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    if not os.environ.get("ANTHROPIC_API_KEY") and not (Path.home() / ".claude").is_dir():
        print("Missing ANTHROPIC_API_KEY and ~/.claude credentials", file=sys.stderr)
        return EX_TEMPFAIL

    _write_agent_json("claude", claude_bin)

    args = [
        claude_bin,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        os.environ.get("SIFT_CLAUDE_PERMISSION_MODE") or "bypassPermissions",
    ]
    allowed_tools = os.environ.get("SIFT_CLAUDE_ALLOWED_TOOLS", "").strip()
    if allowed_tools:
        args.extend(["--allowedTools", allowed_tools])
    model = os.environ.get("SIFT_MODEL", "").strip()
    if model:
        args.extend(["--model", model])
    effort = os.environ.get("SIFT_REASONING_EFFORT", "").strip()
    if effort:
        args.extend(["--effort", effort])

    # The prompt goes on stdin: on Windows the CLI is an npm .cmd shim, and cmd.exe
    # re-parses argv, so quotes, % or & in a prompt would be mangled or executed.
    res = subprocess.run(
        args,
        input=prompt,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
        sys.stdout.flush()
    if res.stderr:
        sys.stderr.write(res.stderr)
        sys.stderr.flush()

    if res.returncode != 0:
        if TRANSIENT_RE.search(res.stderr):
            return EX_TEMPFAIL
        term_err = _extract_terminal_errors(res.stdout)
        if term_err and TRANSIENT_RE.search(term_err):
            return EX_TEMPFAIL
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
