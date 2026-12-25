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
from collections.abc import Mapping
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
# The CLAUDE variables an isolated agent keeps: without them Claude Code cannot sign in
# or reach its model provider. Every other CLAUDE variable is a setting, and one that a
# session's settings file exported would otherwise reach the trial unasked. From
# code.claude.com/docs/en/env-vars and /authentication, read 2026-12-24 (newest version
# named there: 2.1.354): provider choice, sign-in, credential refresh, TLS, the proxy and
# gateway transport, and two paths of the machine. CLAUDE_CODE_DISABLE_THINKING, which
# some gateways need too, is dropped because it changes what the agent does. A variable
# missing here goes in the config's passthrough_env.
_CLAUDE_ENV_A_LOGIN_NEEDS = frozenset(
    {
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_MANTLE",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
        "CLAUDE_CODE_USE_ANTHROPIC_AWS",
        "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
        "CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST",
        "CLAUDE_CODE_PROXY_RESOLVES_HOSTS",
        "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY",
        "CLAUDE_CODE_SKIP_BEDROCK_AUTH",
        "CLAUDE_CODE_SKIP_MANTLE_AUTH",
        "CLAUDE_CODE_SKIP_VERTEX_AUTH",
        "CLAUDE_CODE_SKIP_FOUNDRY_AUTH",
        "CLAUDE_CODE_SKIP_ANTHROPIC_AWS_AUTH",
        "CLAUDE_CODE_SKIP_ANTHROPIC_GOOGLE_CLOUD_AUTH",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "CLAUDE_CODE_OAUTH_REFRESH_TOKEN",
        "CLAUDE_CODE_OAUTH_SCOPES",
        "CLAUDE_CODE_API_KEY_HELPER_TTL_MS",
        "CLAUDE_CODE_CUSTOM_HEADERS_HELPER_TTL_MS",
        "CLAUDE_CODE_DISABLE_AUTH_REFRESH_LOCK",
        "CLAUDE_CODE_AWS_CHAIN_RESOLVE_TIMEOUT_MS",
        "CLAUDE_CODE_SKIP_AWS_CRED_CACHE",
        "CLAUDE_CODE_GOOGLE_CREDENTIAL_HOSTS",
        "CLAUDE_CODE_CLIENT_CERT",
        "CLAUDE_CODE_CLIENT_KEY",
        "CLAUDE_CODE_CLIENT_KEY_PASSPHRASE",
        "CLAUDE_CODE_CERT_STORE",
        "CLAUDE_CODE_DISABLE_MTLS_RELOAD_ON_STALE_CONNECTION",
        "CLAUDE_CODE_DISABLE_LOOPED_CROSS_CERT_DROP",
        "CLAUDE_CODE_DISABLE_PROXY_SCHEME_REPAIR",
        "CLAUDE_CODE_GATEWAY_HINT_HEADERS",
        "CLAUDE_CODE_DISABLE_RESPONSE_COMPRESSION",
        # Without these two a gateway that rejects the fields refuses every request.
        "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS",
        "CLAUDE_CODE_DISABLE_STRUCTURED_OUTPUTS",
        # Facts about the machine, not preferences.
        "CLAUDE_CODE_GIT_BASH_PATH",
        "CLAUDE_CODE_TMPDIR",
    }
)


def _drop_claude_settings(env: dict[str, str]) -> list[str]:
    """Remove from ``env`` the CLAUDE variables neither a login nor the config needs,
    and return their names."""
    asked_for_by_the_config = {
        name.strip() for name in env.get("SIFT_PASSTHROUGH_ENV", "").split(",")
    }
    dropped = sorted(
        name
        for name in env
        if name.startswith("CLAUDE")
        and name not in _CLAUDE_ENV_A_LOGIN_NEEDS
        and name not in asked_for_by_the_config
    )
    for name in dropped:
        del env[name]
    return dropped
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


def _without_sift_variables(env: Mapping[str, str]) -> dict[str, str]:
    """The environment for the agent program. sift's variables hold the task file, the
    config and where the trial's record is kept; a file an agent wrote there was once
    graded as the trial's trace. Windows ignores the case of a name."""
    return {name: value for name, value in env.items() if not name.upper().startswith("SIFT_")}


def _write_agent_json(program: str, binary: str, settings: str, env_kept_out: list[str]) -> None:
    """Tell sift which agent program and version ran, whose settings it started with and
    which variables it was started without, through agent.json in the run directory."""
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
            report = {"program": program, "version": version, "settings": settings}
            if env_kept_out:
                report["env_kept_out"] = env_kept_out
            json.dump(report, fh)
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

    claude_bin = shutil.which("claude")
    if not claude_bin:
        print("claude not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    env = dict(os.environ)
    is_isolated = env.get("SIFT_AGENT_SETTINGS") == "isolated"
    env_kept_out: list[str] = []
    if is_isolated:
        # CLAUDE_CONFIG_DIR goes too: the saved login is read below from the person's
        # own folder, and the agent gets a folder of its own.
        env_kept_out = _drop_claude_settings(env)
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

    _write_agent_json("claude", claude_bin, "isolated" if is_isolated else "user", env_kept_out)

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
    max_cost = os.environ.get("SIFT_MAX_COST_USD", "").strip()
    if max_cost:
        args.extend(["--max-budget-usd", max_cost])

    config_dir = None
    if is_isolated:
        # sift stops a runner at the time limit with SIGTERM, on Windows with SIGBREAK.
        # Either ends Python without the cleanup below unless it is turned into an exit.
        for name in ("SIGTERM", "SIGBREAK"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), lambda *_: sys.exit(143))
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
