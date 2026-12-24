#!/usr/bin/env python3
"""Portable sift runner for OpenAI Codex CLI (cross-OS).

Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.

With SIFT_AGENT_SETTINGS=isolated (agent_settings = "isolated" in the config) Codex starts
with a new CODEX_HOME that holds only the login: none of the config.toml, MCP servers,
plugins, hooks or AGENTS.md of the person running sift. What the workspace itself holds
(AGENTS.md, .codex/) still loads. Skills under ~/.agents/skills also still load, since
Codex finds those through the home folder and not through CODEX_HOME. It needs
CODEX_API_KEY or a saved login in $CODEX_HOME/auth.json.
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
from datetime import datetime, timedelta, timezone
from pathlib import Path

EX_TEMPFAIL = 75
# Codex renews a ChatGPT login that is older than this when it starts
# (TOKEN_REFRESH_INTERVAL in codex-rs/login/src/auth/manager.rs).
_LOGIN_RENEWED_AFTER = timedelta(days=8)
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


def _renewal_is_due(saved_login: Path) -> bool:
    """Whether Codex would renew the saved login the next time it starts."""
    try:
        last_renewed = json.loads(saved_login.read_text(encoding="utf-8"))["last_refresh"]
        age = datetime.now(timezone.utc) - datetime.fromisoformat(last_renewed)
    except (OSError, ValueError, KeyError, TypeError):
        # A login made from an API key has no renewal date and is never renewed.
        return False
    return age >= _LOGIN_RENEWED_AFTER


def _isolated_home(user_home: Path) -> tuple[Path | None, str]:
    """A new CODEX_HOME holding a copy of the saved login, or None and what is missing."""
    saved_login = user_home / "auth.json"
    has_key = bool(os.environ.get("CODEX_API_KEY"))
    if not has_key and not saved_login.is_file():
        return None, f"Isolated agent settings need CODEX_API_KEY or a login in {saved_login}"
    if not has_key and _renewal_is_due(saved_login):
        # Renewing replaces the refresh token. Done in a copy, and by several trials at
        # once, it leaves the person's own file with a token that no longer works.
        return None, (
            f"The Codex login in {saved_login} is due for renewal, which an isolated trial "
            "must not do; run `codex exec hi` once, or set CODEX_API_KEY"
        )
    # Not under the temporary folder: Codex refuses to put its helper programs, such as
    # apply_patch, in a CODEX_HOME there.
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "sift"
    cache.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="codex-home-", dir=cache))
    if not has_key:
        shutil.copy2(saved_login, home / "auth.json")
    return home, ""


def _keep_renewed_login(home: Path, user_home: Path, copied: bytes | None) -> None:
    """Move a login that Codex renewed during the trial to the person's own CODEX_HOME.

    The copy's refresh token stops working once it is used, so without this a renewal
    during a trial would log the person out.
    """
    used, saved = home / "auth.json", user_home / "auth.json"
    try:
        # ponytail: two trials that renew at once still race; one lock file around the
        # trial would close that, if it ever happens.
        if copied is None or used.read_bytes() == copied or saved.read_bytes() != copied:
            return
        replacement = saved.with_name(f"auth.json.sift-{os.getpid()}")
        shutil.copy2(used, replacement)
        os.replace(replacement, saved)
    except OSError as exc:
        print(f"Could not keep the renewed Codex login from {used}: {exc}", file=sys.stderr)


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


def main() -> int:
    prompt = os.environ.get("SIFT_PROMPT")
    if prompt is None:
        print("SIFT_PROMPT is not set", file=sys.stderr)
        return 2

    codex_bin = shutil.which("codex")
    if not codex_bin:
        print("codex not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    env = dict(os.environ)
    is_isolated = env.get("SIFT_AGENT_SETTINGS") == "isolated"
    user_home = Path(env.get("CODEX_HOME") or Path.home() / ".codex")
    isolated_home: Path | None = None
    copied_login: bytes | None = None
    if is_isolated:
        isolated_home, missing = _isolated_home(user_home)
        if isolated_home is None:
            print(missing, file=sys.stderr)
            return EX_TEMPFAIL
        env["CODEX_HOME"] = str(isolated_home)
        if (isolated_home / "auth.json").is_file():
            copied_login = (isolated_home / "auth.json").read_bytes()
    elif not env.get("OPENAI_API_KEY") and not (Path.home() / ".codex").is_dir():
        print("Missing OPENAI_API_KEY and ~/.codex credentials", file=sys.stderr)
        return EX_TEMPFAIL

    _write_agent_json("codex", codex_bin, "isolated" if is_isolated else "user")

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

    if isolated_home is not None:
        # sift stops a runner at the time limit with SIGTERM, which ends Python without
        # the cleanup below unless it is turned into an exit.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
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
            env=env,
        )
    finally:
        if isolated_home is not None:
            _keep_renewed_login(isolated_home, user_home, copied_login)
            shutil.rmtree(isolated_home, ignore_errors=True)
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
