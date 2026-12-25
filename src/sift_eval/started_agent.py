"""The agent that sift starts itself, and the command that runs it for one turn.

Every agent program has a command that takes one prompt and ends. sift runs it with its own
tools and no others, so no session has to be open and no program needs a way to be woken.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from sift_eval import connect
from sift_eval.store import atomic_write_text
from sift_eval.user_config import user_config_dir

# Passed as one argument. On Windows an agent's CLI is an npm .cmd file, and cmd.exe would
# take a quote, a percent sign or a line break in it for its own.
PROMPT = (
    "A person wrote to you in sift. Call the sift tool read_requests, do what each request "
    "that is yours asks with the sift tools, and answer every one. Then end your turn."
)
_PROMPT_SLOT = "{prompt}"
_SIFT_SLOT = "{sift}"


@dataclass(frozen=True)
class StartedAgent:
    """What the person chose. `command` is their own command line, for a program sift has
    no row for; with it, `program` only names the agent."""

    program: str
    model: str = ""
    command: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)


def _claude(agent: StartedAgent, server: Sequence[str]) -> tuple[list[str], dict[str, str]]:
    servers = {"mcpServers": {"sift": {"command": server[0], "args": list(server[1:])}}}
    argv = ["claude", "-p", PROMPT, "--tools", "", "--strict-mcp-config"]
    argv += ["--mcp-config", json.dumps(servers)]
    if agent.model:
        argv += ["--model", agent.model]
    # Last: it takes every argument that follows it.
    return [*argv, "--allowedTools", "mcp__sift"], {}


def _codex(agent: StartedAgent, server: Sequence[str]) -> tuple[list[str], dict[str, str]]:
    # A JSON string or list of strings is the same text in TOML, which -c reads.
    settings = {
        "approval_policy": "never",
        "mcp_servers.sift.command": server[0],
        "mcp_servers.sift.args": list(server[1:]),
        "mcp_servers.sift.default_tools_approval_mode": "approve",
    }
    argv = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only"]
    for key, value in settings.items():
        argv += ["-c", f"{key}={json.dumps(value)}"]
    if agent.model:
        argv += ["--model", agent.model]
    return [*argv, PROMPT], {}


def _opencode(agent: StartedAgent, server: Sequence[str]) -> tuple[list[str], dict[str, str]]:
    config = {
        "mcp": {"sift": {"type": "local", "command": list(server), "enabled": True}},
        "permission": {"*": "deny", "sift_*": "allow"},
    }
    argv = ["opencode", "run", "--format", "json"]
    if agent.model:
        argv += ["--model", agent.model]
    return [*argv, PROMPT], {"OPENCODE_CONFIG_CONTENT": json.dumps(config)}


_Row = Callable[[StartedAgent, Sequence[str]], tuple[list[str], dict[str, str]]]
PROGRAMS: dict[str, _Row] = {"claude": _claude, "codex": _codex, "opencode": _opencode}


def server_command(eval_dir: Path) -> list[str]:
    """`sift mcp` for this eval alone, told that sift started its agent."""
    # By the interpreter that runs this server, and not a `sift` on PATH: that can be
    # another version, which need not know what this one passes it.
    sift_mcp = [sys.executable, "-m", "sift_eval.cli", "mcp"]
    return [*sift_mcp, "--no-remembered", "--started", str(eval_dir)]


def command_for(agent: StartedAgent, eval_dir: Path) -> tuple[list[str], dict[str, str]]:
    """The command that runs the agent for one turn on this eval, and what it adds to the
    environment."""
    server = server_command(eval_dir)
    if agent.command:
        filled = {_PROMPT_SLOT: PROMPT, _SIFT_SLOT: connect.command_line(server)}
        return [filled.get(part, part) for part in agent.command], dict(agent.env)
    argv, env = PROGRAMS[agent.program](agent, server)
    return argv, {**env, **agent.env}


def split_command(line: str) -> list[str]:
    """A command line the person typed as one argument, as its separate arguments."""
    if os.name != "nt":
        return shlex.split(line)
    # This mode leaves a backslash alone, which a Windows path needs. It also leaves the
    # quotes around an argument in place.
    parts = shlex.split(line, posix=False)
    return [part[1:-1] if part[:1] in "\"'" and part[-1:] == part[:1] else part for part in parts]


def choice_path() -> Path:
    return user_config_dir() / "agent.json"


def read_choice() -> StartedAgent | None:
    """The agent the person chose, or None for none and for a file that cannot be used:
    sift starts nothing it was not plainly told to."""
    try:
        saved = json.loads(choice_path().read_text(encoding="utf-8"))
        agent = StartedAgent(
            program=str(saved["program"]),
            model=str(saved.get("model", "")),
            command=tuple(str(part) for part in saved.get("command", ())),
            env={str(key): str(value) for key, value in saved.get("env", {}).items()},
        )
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return agent if agent.command or agent.program in PROGRAMS else None


def write_choice(agent: StartedAgent | None) -> None:
    path = choice_path()
    if agent is None:
        path.unlink(missing_ok=True)
        return
    saved: dict[str, object] = {"program": agent.program}
    for key in ("model", "command", "env"):
        value = getattr(agent, key)
        if value:
            saved[key] = list(value) if key == "command" else value
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(saved, indent=2) + "\n")
