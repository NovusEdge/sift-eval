#!/usr/bin/env python3
"""Portable sift runner for OpenAI Codex CLI (cross-OS).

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
    out: list[str] = []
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
        if obj.get("type") in ("error", "turn.failed"):
            for k in ("error", "message"):
                if obj.get(k) is not None:
                    out.append(json.dumps(obj[k]))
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

    codex_bin = shutil.which("codex")
    if not codex_bin:
        print("codex not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    if not os.environ.get("OPENAI_API_KEY") and not (Path.home() / ".codex").is_dir():
        print("Missing OPENAI_API_KEY and ~/.codex credentials", file=sys.stderr)
        return EX_TEMPFAIL

    _write_agent_json("codex", codex_bin)

    args = [
        codex_bin,
        "exec",
        "--json",
        "--ephemeral",
        "--sandbox",
        os.environ.get("SIFT_CODEX_SANDBOX") or "workspace-write",
    ]
    model = os.environ.get("SIFT_MODEL", "").strip()
    if model:
        args.extend(["--model", model])
    effort = os.environ.get("SIFT_REASONING_EFFORT", "").strip()
    if effort:
        args.extend(["-c", f"model_reasoning_effort={effort}"])

    # With no prompt argument, codex exec reads the prompt from stdin. On Windows the
    # CLI is an npm .cmd shim, and cmd.exe would mangle or execute quotes, % or & in argv.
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
