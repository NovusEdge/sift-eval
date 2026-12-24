#!/usr/bin/env python3
"""Portable sift runner for Claude Code CLI (cross-OS).

WARNING: bypassPermissions grants full shell and file access on the host.
Pair with a sandbox wrapper (e.g. snippets/sandboxes/docker.py) for untrusted repos,
or override SIFT_CLAUDE_PERMISSION_MODE / SIFT_CLAUDE_ALLOWED_TOOLS.
Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.

With SIFT_AGENT_SETTINGS=isolated (agent_settings = "isolated" in the config) Claude Code
starts with an empty config directory: none of the plugins, skills, hooks, MCP servers or
CLAUDE.md of the person running sift, and none of their claude.ai connectors. What the
workspace itself holds (CLAUDE.md, .claude/, .mcp.json) still loads. It needs
ANTHROPIC_API_KEY, CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`) or a saved login in a
file; a login kept in the macOS Keychain is not read.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

EX_TEMPFAIL = 75
# With one of these set, Claude Code signs in without a login saved in its config
# directory. The last two send it to Bedrock or Vertex, which use the cloud's own sign-in.
_SIGNS_IN_WITHOUT_A_SAVED_LOGIN = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
)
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


def _saved_login_token(time_limit_secs: float) -> str | None:
    """The access token of the login Claude Code saved, if it outlasts the trial."""
    user_dir = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        saved = json.loads((user_dir / ".credentials.json").read_text(encoding="utf-8"))
        login = saved["claudeAiOauth"]
        if login["expiresAt"] / 1000 > time.time() + time_limit_secs:
            return str(login["accessToken"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _time_limit_secs() -> float:
    try:
        return float(json.loads(os.environ.get("SIFT_CONFIG_JSON") or "{}")["timeout_secs"])
    except (ValueError, KeyError, TypeError):
        return 0.0


def _write_agent_json(program: str, binary: str, settings: str) -> None:
    """Tell sift which agent program and version ran, and whose settings it started with,
    through agent.json in the run directory."""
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
            json.dump({"program": program, "version": version, "settings": settings}, fh)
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

    claude_bin = shutil.which("claude")
    if not claude_bin:
        print("claude not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    env = dict(os.environ)
    is_isolated = env.get("SIFT_AGENT_SETTINGS") == "isolated"
    if is_isolated:
        if not any(env.get(name) for name in _SIGNS_IN_WITHOUT_A_SAVED_LOGIN):
            # The token goes in the environment and the login file stays where it is: a
            # copy in the new directory could renew the login there, and the refresh
            # token in the person's own file would stop working.
            token = _saved_login_token(_time_limit_secs())
            if token is None:
                print(
                    "Isolated agent settings need ANTHROPIC_API_KEY, CLAUDE_CODE_OAUTH_TOKEN "
                    "(from `claude setup-token`) or a saved Claude Code login that outlasts "
                    "the trial's time limit; start `claude` once to renew a login",
                    file=sys.stderr,
                )
                return EX_TEMPFAIL
            env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    elif not env.get("ANTHROPIC_API_KEY") and not (Path.home() / ".claude").is_dir():
        print("Missing ANTHROPIC_API_KEY and ~/.claude credentials", file=sys.stderr)
        return EX_TEMPFAIL

    _write_agent_json("claude", claude_bin, "isolated" if is_isolated else "user")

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

    config_dir = None
    if is_isolated:
        # sift stops a runner at the time limit with SIGTERM, which ends Python without
        # the cleanup below unless it is turned into an exit.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        if is_isolated:
            config_dir = tempfile.mkdtemp(prefix="sift-claude-")
            env["CLAUDE_CONFIG_DIR"] = config_dir
        res = _run_passing_output_on(args, prompt, env)
    finally:
        if config_dir:
            shutil.rmtree(config_dir, ignore_errors=True)

    if res.returncode != 0:
        if TRANSIENT_RE.search(res.stderr):
            return EX_TEMPFAIL
        term_err = _extract_terminal_errors(res.stdout)
        if term_err and TRANSIENT_RE.search(term_err):
            return EX_TEMPFAIL
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
