#!/usr/bin/env python3
"""Portable sift runner for Pi coding agent CLI (cross-OS).

Exits 75 (EX_TEMPFAIL) on missing binary or transient auth/rate-limit/network errors.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading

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
    last_asst_err = None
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
        if t == "error":
            top_errors.append(obj)
        elif t == "message_end":
            msg = obj.get("message")
            if isinstance(msg, dict) and msg.get("role") == "assistant":
                if msg.get("stopReason") == "error" and msg.get("errorMessage") is not None:
                    last_asst_err = msg["errorMessage"]
                else:
                    last_asst_err = None
    out: list[str] = []
    if last_asst_err is not None:
        out.append(json.dumps(last_asst_err))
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
            json.dump({"program": program, "version": version, "settings": "user"}, fh)
    except OSError:
        pass


def _run_passing_output_on(
    args: list[str], prompt: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the agent with the prompt on stdin, and pass on what it prints as it prints it.

    sift stops a runner at the time limit. Output held back until the agent exited was
    lost then, and the trial had no trace.
    """
    # The prompt goes on stdin: on Windows the CLI is an npm .cmd shim, and cmd.exe
    # re-parses argv, so quotes, % or & in a prompt would be mangled or executed.
    # The agent is not told where the trial's record is kept. A file it wrote there was
    # once graded as the trial's trace.
    runner_env = os.environ if env is None else env
    agent_env = {name: value for name, value in runner_env.items() if name != "SIFT_RUN_DIR"}
    proc = subprocess.Popen(
        args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=agent_env,
    )
    printed: dict[str, list[str]] = {"stdout": [], "stderr": []}

    def pass_on(name: str) -> None:
        ours = getattr(sys, name)
        for line in getattr(proc, name):
            printed[name].append(line)
            ours.write(line)
            ours.flush()

    # Daemon threads, so a stop signal ends the runner while the agent still holds a pipe.
    readers = [threading.Thread(target=pass_on, args=(name,), daemon=True) for name in printed]
    for reader in readers:
        reader.start()
    try:
        proc.stdin.write(prompt)
        proc.stdin.close()
    except OSError:
        pass  # The agent exited without reading its prompt; its exit code says why.
    for reader in readers:
        reader.join()
    return subprocess.CompletedProcess(
        args, proc.wait(), "".join(printed["stdout"]), "".join(printed["stderr"])
    )


def main() -> int:
    prompt = os.environ.get("SIFT_PROMPT")
    if prompt is None:
        print("SIFT_PROMPT is not set", file=sys.stderr)
        return 2

    pi_bin = shutil.which("pi")
    if not pi_bin:
        print("pi not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    if os.environ.get("SIFT_AGENT_SETTINGS") == "isolated":
        # Running on would save a trial that looks isolated and is not.
        print("run-pi.py cannot start pi with isolated agent settings", file=sys.stderr)
        return EX_TEMPFAIL

    _write_agent_json("pi", pi_bin)

    args = [pi_bin, "--mode", "json", "--no-session", "-p"]
    model = os.environ.get("SIFT_MODEL", "").strip()
    if model:
        args.extend(["--model", model])
    effort = os.environ.get("SIFT_REASONING_EFFORT", "").strip()
    if effort:
        args.extend(["--thinking", effort])

    res = _run_passing_output_on(args, prompt)

    if res.returncode != 0:
        if TRANSIENT_RE.search(res.stderr):
            return EX_TEMPFAIL
        term_err = _extract_terminal_errors(res.stdout)
        if term_err and TRANSIENT_RE.search(term_err):
            return EX_TEMPFAIL
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
