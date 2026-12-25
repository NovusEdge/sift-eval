#!/usr/bin/env python3
"""Portable sift runner for OpenAI Codex CLI (cross-OS).

Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.

With SIFT_AGENT_SETTINGS=isolated (agent_settings = "isolated" in the config) Codex starts
with a new CODEX_HOME that holds only the login: none of the config.toml, MCP servers,
plugins, hooks or AGENTS.md of the person running sift. The workspace's own AGENTS.md
still loads; its .codex/ folder does not, because Codex reads that only in a project the
person's config.toml marks as trusted. Skills under ~/.agents/skills also still load,
since Codex finds those through the home folder and not through CODEX_HOME. It needs
CODEX_API_KEY or a saved login in $CODEX_HOME/auth.json.
"""

from __future__ import annotations

import base64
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
from datetime import datetime, timedelta, timezone
from pathlib import Path

EX_TEMPFAIL = 75
# When Codex renews a ChatGPT login, from proactive_refresh_reason in
# codex-rs/login/src/auth/manager.rs: this long before the access token ends, or, for a
# token that carries no end date, once the login is this old.
_RENEWED_BEFORE_TOKEN_ENDS = timedelta(minutes=5)
_RENEWED_WHEN_OLDER_THAN = timedelta(days=8)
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


def _tokens(login_text: bytes | str) -> dict:
    """The `tokens` table of an auth.json, or an empty one when the text holds none."""
    try:
        tokens = json.loads(login_text)["tokens"]
    except (ValueError, KeyError, TypeError):
        return {}
    return tokens if isinstance(tokens, dict) else {}


def _renewal_time(login_text: str) -> datetime | None:
    """When Codex will next renew this login by itself, or None for one it never renews."""
    try:
        # The end date is a claim in the middle part of the access token.
        claims = str(_tokens(login_text)["access_token"]).split(".")[1]
        token_ends = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))["exp"]
        return datetime.fromtimestamp(float(token_ends), timezone.utc) - _RENEWED_BEFORE_TOKEN_ENDS
    except (KeyError, IndexError, ValueError, TypeError, OverflowError, OSError):
        pass
    try:
        last_renewed = json.loads(login_text).get("last_refresh")
    except (ValueError, AttributeError):
        return None
    if last_renewed is None:
        # A login made from an API key has no renewal date and is never renewed.
        return None
    try:
        # Codex writes nine digits of a second and a Z, which Python 3.10 cannot read.
        readable = re.sub(r"(\.\d{6})\d*", r"\1", str(last_renewed)).replace("Z", "+00:00")
        renewed_at = datetime.fromisoformat(readable)
    except ValueError:
        # A date that cannot be read is taken as due: starting would risk the login.
        return datetime.min.replace(tzinfo=timezone.utc)
    if renewed_at.tzinfo is None:
        renewed_at = renewed_at.replace(tzinfo=timezone.utc)
    return renewed_at + _RENEWED_WHEN_OLDER_THAN


def _time_limit() -> timedelta:
    try:
        seconds = float(json.loads(os.environ.get("SIFT_CONFIG_JSON") or "{}")["timeout_secs"])
    except (ValueError, KeyError, TypeError):
        seconds = 0.0
    return timedelta(seconds=seconds)


def _why_the_login_cannot_be_copied(saved_login: Path) -> str | None:
    """Renewing replaces the refresh token, and the old one stops working. Done in a copy,
    that leaves the person's own file with a dead token until the trial ends, so a login
    Codex would renew before the trial's time limit is not copied."""
    try:
        renewal = _renewal_time(saved_login.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        # ValueError: a file that is not text.
        return f"The Codex login in {saved_login} cannot be read: {exc}"
    now = datetime.now(timezone.utc)
    if renewal is None or renewal > now + _time_limit():
        return None
    if renewal <= now:
        return (
            f"The Codex login in {saved_login} is due for renewal, which an isolated trial "
            "must not do. Start `codex` once, or set CODEX_API_KEY."
        )
    minutes = int((renewal - now).total_seconds() // 60) + 1
    return (
        f"Codex will renew the login in {saved_login} in about {minutes} min, before this "
        "trial's time limit, which an isolated trial must not do. Wait until then and "
        "start `codex` once, lower timeout_secs, or set CODEX_API_KEY."
    )


def _new_codex_home() -> Path:
    # Not under the temporary folder: Codex refuses to put its helper programs, such as
    # apply_patch, in a CODEX_HOME there.
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "sift"
    cache.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="codex-home-", dir=cache))


def _renewed_login_is_safe(used: Path, saved: Path, copied: bytes | None) -> bool:
    """Move a login that Codex renewed during the trial to the person's own CODEX_HOME.

    The copied refresh token stops working once it is used, so a renewal that stayed in
    the trial's home would log the person out. False means the renewed login is only in
    `used`, which then must not be removed.
    """
    try:
        renewed = used.read_bytes() if copied is not None else copied
    except OSError:
        return True
    if renewed is None or renewed == copied:
        return True
    old, new = _tokens(copied), _tokens(renewed)
    is_a_renewal = (
        bool(new.get("refresh_token"))
        and new.get("refresh_token") != old.get("refresh_token")
        and new.get("account_id") == old.get("account_id")
    )
    if not is_a_renewal:
        # Something other than a renewal changed the copy, such as a write cut short or
        # the agent itself. The person's login still works and is left alone.
        return True
    try:
        if saved.read_bytes() != copied:
            # The person's own Codex wrote a login meanwhile; theirs is the newer one.
            return True
        replacement = saved.with_name(f"{saved.name}.sift-{os.getpid()}")
        # Made unreadable to others from the first byte, as Codex keeps the file.
        handle = os.open(replacement, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(handle, "wb") as fh:
                fh.write(renewed)
            os.replace(replacement, saved)
        except OSError:
            replacement.unlink(missing_ok=True)
            raise
    except OSError as exc:
        print(
            f"Codex renewed its login during the trial and it could not be saved to {saved} "
            f"({exc}). The login that works is in {used}: copy it over {saved}.",
            file=sys.stderr,
        )
        return False
    return True


def _without_sift_variables(env: Mapping[str, str]) -> dict[str, str]:
    """The environment for the agent program. sift's variables hold the task file, the
    config and where the trial's record is kept; a file an agent wrote there was once
    graded as the trial's trace. Windows ignores the case of a name."""
    return {name: value for name, value in env.items() if not name.upper().startswith("SIFT_")}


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
    if os.environ.get("SIFT_MAX_COST_USD"):
        # Codex prints its token counts once, when the turn is over.
        print("run-codex.py cannot stop Codex at a cost: remove max_cost_usd", file=sys.stderr)
        return EX_TEMPFAIL

    env = dict(os.environ)
    if env.get("SIFT_AGENT_SETTINGS") != "isolated":
        if not env.get("OPENAI_API_KEY") and not (Path.home() / ".codex").is_dir():
            print("Missing OPENAI_API_KEY and ~/.codex credentials", file=sys.stderr)
            return EX_TEMPFAIL
        _write_agent_json("codex", codex_bin, "user")
        return _run_codex(codex_bin, prompt, env)

    # The file a symlinked auth.json points to is the one to read and, after a renewal,
    # to write: replacing the link would leave the real file with a dead token.
    saved_login = (Path(env.get("CODEX_HOME") or Path.home() / ".codex") / "auth.json").resolve()
    if not env.get("CODEX_API_KEY"):
        if not saved_login.is_file():
            print(
                f"Isolated agent settings need CODEX_API_KEY or a login in {saved_login}",
                file=sys.stderr,
            )
            return EX_TEMPFAIL
        refusal = _why_the_login_cannot_be_copied(saved_login)
        if refusal:
            print(refusal, file=sys.stderr)
            return EX_TEMPFAIL

    # sift stops a runner at the time limit with SIGTERM, on Windows with SIGBREAK. Either
    # ends Python without the cleanup below unless it is turned into an exit. Set before
    # the login is copied.
    for name in ("SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit(143))
    isolated_home: Path | None = None
    copied_login: bytes | None = None
    try:
        try:
            # The directory is known to the cleanup below before the login goes into it.
            isolated_home = _new_codex_home()
            if not env.get("CODEX_API_KEY"):
                shutil.copy2(saved_login, isolated_home / "auth.json")
                copied_login = (isolated_home / "auth.json").read_bytes()
        except OSError as exc:
            # Codex never started, so this is not the agent's failure.
            print(f"Could not set up an isolated CODEX_HOME: {exc}", file=sys.stderr)
            return EX_TEMPFAIL
        env["CODEX_HOME"] = str(isolated_home)
        _write_agent_json("codex", codex_bin, "isolated")
        return _run_codex(codex_bin, prompt, env)
    finally:
        if isolated_home is not None and _renewed_login_is_safe(
            isolated_home / "auth.json", saved_login, copied_login
        ):
            shutil.rmtree(isolated_home, ignore_errors=True)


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


def _run_codex(codex_bin: str, prompt: str, env: dict[str, str]) -> int:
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

    # With no prompt argument, codex exec reads the prompt from stdin.
    res = _run_passing_output_on(args, prompt, env)

    if res.returncode != 0:
        if TRANSIENT_RE.search(res.stderr):
            return EX_TEMPFAIL
        term_err = _extract_terminal_errors(res.stdout)
        if term_err and TRANSIENT_RE.search(term_err):
            return EX_TEMPFAIL
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
