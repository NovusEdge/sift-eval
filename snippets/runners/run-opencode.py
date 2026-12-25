#!/usr/bin/env python3
"""Portable sift runner for the opencode CLI (cross-OS).

Written against opencode 1.18.33. Report a mismatch with a later version as a bug.

WARNING: --auto approves every permission request opencode's own config does not deny,
which gives the agent shell and file access on the host. Pair with a sandbox wrapper
(e.g. snippets/sandboxes/docker.py) for untrusted repos, or set SIFT_OPENCODE_AUTO=0 to
have opencode reject what it would otherwise ask about. opencode then stops the session
at the first rejected request and still exits 0, so the trial is recorded as ok with
whatever the agent had said so far.
Exits 75 (EX_TEMPFAIL) on missing binary or transient auth/rate-limit/network errors.

With SIFT_AGENT_SETTINGS=isolated (agent_settings = "isolated" in the config) opencode
starts with home, config, data and state folders of its own: none of the opencode.json,
plugins, MCP servers, agents, skills or instruction files of the person running sift, the
skills in ~/.agents/skills and ~/.claude/skills included. The workspace's own still load.
The saved login is linked in. HOME stays, and so do the settings of git, uv and the other
tools the agent runs. A provider that only the person's opencode.json defines is missing:
define it in OPENCODE_CONFIG_CONTENT under [env] in the config.

With SIFT_MAX_COST_USD (max_cost_usd in the config) opencode is stopped after the step that
reaches that many US dollars. opencode prints no cost for the steps of a subagent, so deny
the `task` tool in OPENCODE_CONFIG_CONTENT when the limit has to hold.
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
from collections.abc import Mapping
from pathlib import Path

EX_TEMPFAIL = 75
EXIT_COST_LIMIT = 1
# The OPENCODE_ variables of the calling shell that an isolated start keeps, from the names
# in opencode 1.18.33. The others change what the agent does.
_OPENCODE_ENV_A_TRIAL_NEEDS = frozenset(
    {
        # The login.
        "OPENCODE_API_KEY",
        "OPENCODE_AUTH_CONTENT",
        "OPENCODE_CONSOLE_TOKEN",
        # Where the list of models comes from, which a machine without network sets.
        "OPENCODE_DISABLE_MODELS_FETCH",
        "OPENCODE_MODELS_PATH",
        "OPENCODE_MODELS_URL",
        # Facts about the machine.
        "OPENCODE_DISABLE_AUTOUPDATE",
        "OPENCODE_GIT_BASH_PATH",
    }
)
_XDG_FOLDERS = {
    "XDG_CONFIG_HOME": ".config",
    "XDG_DATA_HOME": ".local/share",
    "XDG_STATE_HOME": ".local/state",
}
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


def _drop_opencode_settings(env: dict[str, str]) -> list[str]:
    """Remove from ``env`` the OPENCODE_ variables neither a login nor the config needs,
    and return their names."""
    asked_for_by_the_config = {
        name.strip() for name in env.get("SIFT_PASSTHROUGH_ENV", "").split(",")
    }
    dropped = sorted(
        name
        for name in env
        if name.startswith("OPENCODE_")
        and name not in _OPENCODE_ENV_A_TRIAL_NEEDS
        and name not in asked_for_by_the_config
    )
    for name in dropped:
        del env[name]
    return dropped


def _link_other_programs_folders(persons: Path, trials: Path) -> None:
    """The commands an agent runs read the XDG folders too: uv keeps its Pythons in one and
    git its settings in another. Those must be there, or a trial fails for lack of them."""
    try:
        for entry in persons.iterdir():
            if entry.name.lower() != "opencode":
                os.symlink(entry, trials / entry.name, target_is_directory=entry.is_dir())
    except OSError:
        # The folder does not exist, or this is Windows, which lets only some users make
        # links and where programs seldom keep anything in these folders.
        pass


def _link_login(saved: Path, link: Path) -> None:
    """opencode renews a login by writing into its file, so through a link the renewal
    reaches the person's own file. After a renewal in a copy, that file would hold a
    refresh token that no longer works."""
    try:
        os.symlink(saved, link)
    except OSError:
        os.link(saved, link)


def _isolate(env: dict[str, str], root: Path) -> None:
    """Point opencode at folders under ``root`` that hold nothing of the person's setup."""
    # Only opencode reads this variable. A new HOME would do the same for opencode, and
    # take away the settings and caches of every other program the agent runs.
    env["OPENCODE_TEST_HOME"] = str(root / "home")
    (root / "home").mkdir()
    for variable, default in _XDG_FOLDERS.items():
        persons = Path(env.get(variable) or Path.home() / default).absolute()
        trials = root / variable.lower()
        (trials / "opencode").mkdir(parents=True)
        _link_other_programs_folders(persons, trials)
        env[variable] = str(trials)
        # Resolved, because a hard link to a link is not one to the login.
        saved_login = (persons / "opencode" / "auth.json").resolve()
        if variable == "XDG_DATA_HOME" and saved_login.is_file():
            _link_login(saved_login, trials / "opencode" / "auth.json")


def _uses_only_folders_in(root: Path, binary: str, env: Mapping[str, str]) -> bool:
    """Whether opencode itself says so. OPENCODE_TEST_HOME is in none of its docs, and a
    version without it would load the person's skills and say nothing."""
    try:
        res = subprocess.run(
            [binary, "debug", "paths"],
            env=_without_sift_variables(env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    folders = dict(line.split(None, 1) for line in res.stdout.splitlines() if " " in line.strip())
    return all(
        Path(folders.get(name, "")).is_relative_to(root)
        for name in ("home", "config", "data", "state")
    )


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


class _CostWatch:
    """Adds up what opencode says each step cost, and says when to stop."""

    def __init__(self, limit_usd: float | None) -> None:
        self.limit_usd = limit_usd
        self.spent_usd = 0.0
        self.has_unpriced_step = False

    def must_stop_after(self, line: str) -> bool:
        if self.limit_usd is None or '"step_finish"' not in line:
            return False
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            return False
        # A tool's output can hold the same text, inside an event of another type.
        if not isinstance(event, dict) or event.get("type") != "step_finish":
            return False
        part = event.get("part")
        part = part if isinstance(part, dict) else {}
        cost = part.get("cost")
        tokens = part.get("tokens")
        if isinstance(cost, int | float) and cost > 0:
            self.spent_usd += cost
        elif isinstance(tokens, dict) and (tokens.get("input") or tokens.get("output")):
            # opencode prints 0 for a model it has no price for.
            self.has_unpriced_step = True
        return self.has_unpriced_step or self.spent_usd >= self.limit_usd


def _stop_agent(proc: subprocess.Popen[str]) -> None:
    if os.name == "nt":
        # terminate() would end only the npm .cmd shim and leave opencode running.
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False
        )
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def _run_passing_output_on(
    args: list[str], prompt: str, env: dict[str, str], watch: _CostWatch
) -> subprocess.CompletedProcess[str]:
    """Run the agent with the prompt on stdin, and pass on what it prints as it prints it.

    sift stops a runner at the time limit. Output held back until the agent exited was
    lost then, and the trial had no trace.
    """
    # The prompt goes on stdin: on Windows the CLI is an npm .cmd shim, and cmd.exe
    # re-parses argv, so quotes, % or & in a prompt would be mangled or executed.
    agent_env = _without_sift_variables(env)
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
    is_stopped = threading.Event()

    def pass_on(name: str) -> None:
        ours = getattr(sys, name)
        for line in getattr(proc, name):
            printed[name].append(line)
            ours.write(line)
            ours.flush()
            if name == "stdout" and not is_stopped.is_set() and watch.must_stop_after(line):
                is_stopped.set()
                _stop_agent(proc)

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
        # A command that a stopped agent had started can hold the pipe open for good.
        while reader.is_alive() and not is_stopped.is_set():
            reader.join(timeout=0.5)
        reader.join(timeout=5)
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

    env = dict(os.environ)
    if env.get("SIFT_AGENT_SETTINGS") != "isolated":
        _write_agent_json("opencode", opencode_bin, "user", [])
        return _run_opencode(opencode_bin, prompt, env)

    # sift stops a runner at the time limit with SIGTERM, on Windows with SIGBREAK. Either
    # ends Python without the cleanup below unless it is turned into an exit.
    for name in ("SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit(143))
    root: Path | None = None
    try:
        try:
            root = Path(tempfile.mkdtemp(prefix="sift-opencode-"))
            env_kept_out = _drop_opencode_settings(env)
            _isolate(env, root)
        except OSError as exc:
            # opencode never started, so this is not the agent's failure.
            print(f"Could not set up isolated folders for opencode: {exc}", file=sys.stderr)
            return EX_TEMPFAIL
        if not _uses_only_folders_in(root, opencode_bin, env):
            # Running on would save a trial that looks isolated and is not.
            print(
                "This version of opencode does not keep to the folders of an isolated start, "
                "according to `opencode debug paths`",
                file=sys.stderr,
            )
            return EX_TEMPFAIL
        _write_agent_json("opencode", opencode_bin, "isolated", env_kept_out)
        return _run_opencode(opencode_bin, prompt, env)
    finally:
        if root is not None:
            shutil.rmtree(root, ignore_errors=True)


def _run_opencode(opencode_bin: str, prompt: str, env: dict[str, str]) -> int:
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

    limit = os.environ.get("SIFT_MAX_COST_USD", "").strip()
    watch = _CostWatch(float(limit) if limit else None)
    res = _run_passing_output_on(args, prompt, env, watch)

    if watch.has_unpriced_step:
        print(
            f"opencode has no price for the model {model or '(its default)'}, so max_cost_usd "
            "cannot be kept. Give the model a cost in OPENCODE_CONFIG_CONTENT under [env]",
            file=sys.stderr,
        )
        return EX_TEMPFAIL
    if watch.limit_usd is not None and watch.spent_usd >= watch.limit_usd:
        print(
            f"stopped at the cost limit of ${watch.limit_usd:g}: spent ${watch.spent_usd:.4g}",
            file=sys.stderr,
        )
        return EXIT_COST_LIMIT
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
