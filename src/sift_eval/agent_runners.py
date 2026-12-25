"""The bundled agent runners, and the files that add one to an eval folder."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

# The wheel carries snippets/runners as sift_eval/runners (see pyproject.toml). A checkout
# and an editable install import the package from src/, which has no such folder.
_IN_WHEEL = Path(__file__).resolve().parent / "runners"
_IN_CHECKOUT = Path(__file__).resolve().parents[2] / "snippets" / "runners"

AGENTS: dict[str, str] = {
    "claude": "Claude Code CLI (claude -p)",
    "codex": "OpenAI Codex CLI (codex exec)",
    "pi": "Pi coding agent CLI (pi)",
    "opencode": "opencode CLI (opencode run)",
}

# For each agent: the model line, what the runner reads beyond the shared variables,
# whether it can start isolated, and the variables a sandbox wrapper has to forward.
_CONFIG_PARTS: dict[str, tuple[str, str, bool, tuple[str, ...]]] = {
    "claude": (
        "# Passed to `claude --model` as SIFT_MODEL, so it takes the names Claude Code takes.\n"
        "# Left out, Claude Code picks its own default.\n"
        '# model = ""\n',
        "# run-claude.py also reads these, set under [env] at the end of this file:\n"
        "#   SIFT_CLAUDE_PERMISSION_MODE  default bypassPermissions: full shell and file\n"
        "#                                access on this machine unless there is a sandbox\n"
        "#   SIFT_CLAUDE_ALLOWED_TOOLS    passed to --allowedTools\n",
        True,
        ("HOME", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"),
    ),
    "codex": (
        "# Passed to `codex exec --model` as SIFT_MODEL, so it takes the names Codex takes.\n"
        "# Left out, Codex picks its own default.\n"
        '# model = ""\n',
        "# run-codex.py also reads this, set under [env] at the end of this file:\n"
        "#   SIFT_CODEX_SANDBOX  passed to --sandbox, default workspace-write\n",
        True,
        ("HOME", "OPENAI_API_KEY", "CODEX_API_KEY"),
    ),
    "pi": (
        "# Passed to `pi --model` as SIFT_MODEL, so it takes the names pi takes.\n"
        "# Left out, pi picks its own default.\n"
        '# model = ""\n',
        "",
        False,
        ("HOME", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_CLOUD_PROJECT"),
    ),
    "opencode": (
        "# Passed to `opencode run --model` as SIFT_MODEL, written provider/model.\n"
        "# Left out, opencode picks its own default.\n"
        '# model = ""\n',
        "# run-opencode.py also reads this, set under [env] at the end of this file:\n"
        "#   SIFT_OPENCODE_AUTO  default 1, which passes --auto and approves what opencode's\n"
        "#                       own config does not deny; 0 rejects those requests\n",
        False,
        ("HOME", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_CLOUD_PROJECT"),
    ),
}


def config_text(name: str) -> str:
    model_lines, own_variables, can_isolate, passthrough = _CONFIG_PARTS[name]
    settings_lines = (
        '# agent_settings = "isolated" starts the agent without your own plugins, skills,\n'
        "# hooks and MCP servers (SIFT_AGENT_SETTINGS).\n"
        '# agent_settings = "isolated"\n'
        if can_isolate
        else f"# run-{name}.py cannot start isolated: it refuses agent_settings = \"isolated\".\n"
    )
    forwarded = ", ".join(f'"{variable}"' for variable in passthrough)
    return (
        f'name = "{name}"\n'
        f'runner = "../runners/run-{name}.py"\n'
        "timeout_secs = 600\n"
        "# Named, so that which parser reads the agent's steps does not depend on a file\n"
        "# in the trial folder, which the agent can reach.\n"
        f'trace_parser = "{name}"\n\n'
        f"{model_lines}\n"
        "# Passed as SIFT_REASONING_EFFORT, in the program's own terms.\n"
        '# reasoning_effort = ""\n\n'
        f"{settings_lines}\n"
        "# The variables a sandbox wrapper forwards.\n"
        f"passthrough_env = [{forwarded}]\n"
        + (f"\n{own_variables}# [env]\n" if own_variables else "")
    )


def runner_paths(name: str, eval_dir: Path) -> tuple[Path, Path]:
    return eval_dir / "runners" / f"run-{name}.py", eval_dir / "configs" / f"{name}.toml"


def add_runner(
    name: str, eval_dir: Path, *, force: bool, say: Callable[[str], object] = print
) -> None:
    """Write the runner and its config, leaving a file that exists unless `force`."""
    runner, config = runner_paths(name, eval_dir)
    source_dir = _IN_WHEEL if _IN_WHEEL.is_dir() else _IN_CHECKOUT
    for dest in (runner, config):
        if dest.exists() and not force:
            say(f"skip existing {dest}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest == runner:
            # A copy and not a link, because the file is the user's to edit.
            shutil.copyfile(source_dir / runner.name, runner)
            runner.chmod(runner.stat().st_mode | 0o111)
        else:
            config.write_text(config_text(name), encoding="utf-8")
        say(f"wrote {dest}")
