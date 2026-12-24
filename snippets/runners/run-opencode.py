#!/usr/bin/env python3
"""Portable sift runner for the opencode CLI (cross-OS).

Written against opencode 1.18.33, and run with that version against a stand-in model
provider, not a real one. Report a mismatch with a later version as a bug.

WARNING: --auto approves every permission request opencode's own config does not deny,
which gives the agent shell and file access on the host. Pair with a sandbox wrapper
(e.g. snippets/sandboxes/docker.py) for untrusted repos, or set SIFT_OPENCODE_AUTO=0 to
have opencode reject what it would otherwise ask about. opencode then stops the session
at the first rejected request and still exits 0, so the trial is recorded as ok with
whatever the agent had said so far.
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
from collections.abc import Mapping

EX_TEMPFAIL = 75
TRANSIENT_STATUS_CODES = {401, 403, 429, 502, 503, 529}
TRANSIENT_RE = re.compile(
    r"((HTTP[/ ]+(1\.[01] )?|status[_ ]?(code)?[ :=]+|error[_ ]?(code)?[ :=]+)"
    r"(401|403|429|502|503)\b|rate[_ -]?limit|too many requests|overloaded_error|"
    r"invalid[_ -]?api[_ -]?key|api key not valid|authentication[_ -]?error|unauthorized|"
    r"ProviderAuthError|oauth.{0,20}(expired|invalid|failed)|token refresh failed|"
    r"ECONNREFUSED|ENOTFOUND|"
    r"ETIMEDOUT|could not resolve host)",
    re.IGNORECASE,
)
# opencode prints this line for each request it rejects, with the agent's command in it.
PERMISSION_LINE = "permission requested:"


def _has_transient_error_event(stdout: str) -> bool:
    """Whether opencode printed an error event for a failure worth retrying.

    An error event carries the provider's HTTP status in `error.data.statusCode`, and
    `error.data.isRetryable` is true for a failure to connect.
    """
    # Not splitlines: opencode prints U+2028 raw inside a string, and that would cut the line.
    for line in stdout.split("\n"):
        s = line.strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except (ValueError, RecursionError):
            continue
        error = obj.get("error") if isinstance(obj, dict) and obj.get("type") == "error" else None
        if not isinstance(error, dict):
            continue
        data = error.get("data")
        data = data if isinstance(data, dict) else {}
        status = data.get("statusCode")
        if data.get("isRetryable") is True:
            return True
        if isinstance(status, int) and status in TRANSIENT_STATUS_CODES:
            return True
        if TRANSIENT_RE.search(f"{error.get('name', '')} {data.get('message', '')}"):
            return True
    return False


def _without_sift_variables(env: Mapping[str, str]) -> dict[str, str]:
    """The environment for the agent program. sift's variables hold the task file, the
    config and where the trial's record is kept; a file an agent wrote there was once
    graded as the trial's trace. Windows ignores the case of a name."""
    return {name: value for name, value in env.items() if not name.upper().startswith("SIFT_")}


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
            env=_without_sift_variables(os.environ),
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
    agent_env = _without_sift_variables(os.environ if env is None else env)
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

    opencode_bin = shutil.which("opencode")
    if not opencode_bin:
        print("opencode not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    if os.environ.get("SIFT_AGENT_SETTINGS") == "isolated":
        # Running on would save a trial that looks isolated and is not.
        print("run-opencode.py cannot start opencode with isolated agent settings", file=sys.stderr)
        return EX_TEMPFAIL

    _write_agent_json("opencode", opencode_bin)

    # --thinking makes opencode print the model's reasoning, which the trajectory records.
    # --dir, because opencode takes its working folder from PWD and not from the folder
    # it is started in. sift sets PWD too; this holds when the runner is started without it.
    args = [opencode_bin, "run", "--format", "json", "--thinking", "--dir", os.getcwd()]
    if os.environ.get("SIFT_OPENCODE_AUTO", "1").strip() != "0":
        args.append("--auto")
    model = os.environ.get("SIFT_MODEL", "").strip()
    if model:
        args.extend(["--model", model])
    effort = os.environ.get("SIFT_REASONING_EFFORT", "").strip()
    if effort:
        args.extend(["--variant", effort])

    res = _run_passing_output_on(args, prompt)

    if res.returncode != 0:
        # A rejected command's own text must not read as a provider failure.
        own_stderr = "\n".join(
            line for line in res.stderr.split("\n") if PERMISSION_LINE not in line
        )
        if TRANSIENT_RE.search(own_stderr) or _has_transient_error_event(res.stdout):
            return EX_TEMPFAIL
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
