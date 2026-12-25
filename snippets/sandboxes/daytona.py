#!/usr/bin/env python3
"""Daytona cloud sandbox wrapper for sift (cross-OS, no dependencies).

Runs a runner or a check in a Daytona sandbox of its own and deletes the sandbox after.

Usage:
  daytona.py --mode <runner|checker> --workspace <ws> --run-dir <dir> -- <cmd...>
  daytona.py --cleanup   (deletes every sandbox this wrapper made, running ones included)

Needs DAYTONA_API_KEY, which never goes into the sandbox. The sandbox needs sh, tar, base64
and timeout, and what the command itself starts. Exits 75 (EX_TEMPFAIL) when the sandbox
could not be made, reached or read.

A check has no network. A runner has the network of the account unless
SIFT_DAYTONA_ALLOW_DOMAINS is set. The runner script is copied in, and agent.json,
usage.json and trace.jsonl come back from its run directory.

A task can bring its own image, with these two keys in its file:
  sandbox_image    The image to start from, such as one with the repository's dependencies
  sandbox_workdir  The folder in that image with the repository, a git checkout of the same
                   files as the task's `workspace`. The runner works there, and what it
                   changed is applied to the workspace as a patch. Without this key the
                   workspace is copied in and out

Optional environment variables, which a config sets under [env]:
  SIFT_DAYTONA_ALLOW_DOMAINS  The only domains a runner can reach, separated by commas
  SIFT_DAYTONA_IMAGE_RUN      A shell command added to the task's image when it is built, with
                              network, such as one that installs the agent
  SIFT_DAYTONA_SNAPSHOT       The snapshot for a task without an image (default: Daytona's)
  SIFT_DAYTONA_CPU, SIFT_DAYTONA_MEMORY_GB, SIFT_DAYTONA_DISK_GB
  SIFT_DAYTONA_TARGET         The region, such as "eu"
  SIFT_DAYTONA_TIMEOUT        Seconds the command may run. Set the config's timeout_secs
                              higher by the time an image takes to build: at that limit sift
                              ends this wrapper, and the agent's changes are lost
"""

from __future__ import annotations

import base64
import http.client
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

EX_TEMPFAIL = 75
_API = os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api").rstrip("/")
_REMOTE = "/tmp/sift"
_REMOTE_WORK = f"{_REMOTE}/work"
_REMOTE_RUN = f"{_REMOTE}/run"
_LABELS = {"sift.managed": "true"}

_POLL_SECS = float(os.environ.get("SIFT_DAYTONA_POLL_SECS", "3"))
_MAX_OUTPUT_PER_POLL = 2_000_000
_IMAGE_BUILD_SECS = 1800
# Once nobody polls it any more, a sandbox stops after this time and is then deleted. That
# ends one whose wrapper was killed.
_AUTO_STOP_MINUTES = 15
_TIMED_OUT = 124
_RUNNER_FILES = ("agent.json", "usage.json", "trace.jsonl")
_MAX_RUNNER_FILE_BYTES = 50_000_000
# Values of this machine that break a program in the sandbox, and the key to the account.
_NOT_FORWARDED = frozenset(
    {
        "DAYTONA_API_KEY",
        "HOME",
        "LOGNAME",
        "PATH",
        "PWD",
        "SHELL",
        "SIFT_RUN_DIR",
        "SIFT_WORKSPACE",
        "TMPDIR",
        "USER",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
    }
)


class DaytonaError(Exception):
    """Daytona did not do what was asked. Never the agent's failure."""


def _request(
    method: str, url: str, body: bytes | None = None, *, content_type: str = "application/json",
    tries: int = 1, timeout: float = 60,
) -> bytes:
    """One call to Daytona. Repeat only a call that may run twice."""
    request = urllib.request.Request(url, data=body, method=method)
    request.add_header("Authorization", f"Bearer {os.environ['DAYTONA_API_KEY']}")
    request.add_header("User-Agent", "sift-daytona-wrapper")
    if body is not None:
        request.add_header("Content-Type", content_type)
    where = f"{method} {urllib.parse.urlsplit(url).path}"
    problem = ""
    for attempt in range(tries):
        if attempt:
            time.sleep(min(2**attempt, 20))
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            problem = f"HTTP {exc.code}: {exc.read(600).decode('utf-8', 'replace')}"
            if exc.code != 429 and exc.code < 500:
                break
        except (OSError, http.client.HTTPException) as exc:
            problem = f"{type(exc).__name__}: {exc}"
    raise DaytonaError(f"{where} failed: {problem}")


class Sandbox:
    """One sandbox. Made by `start`, and gone after the `with` block."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._toolbox = ""

    def __enter__(self) -> Sandbox:
        return self

    def __exit__(self, *_: object) -> None:
        self.delete()

    def start(
        self,
        *,
        dockerfile: str | None = None,
        block_network: bool = False,
        allow_domains: str = "",
    ) -> None:
        spec: dict[str, Any] = {
            "name": self.name,
            "labels": _LABELS,
            "autoStopInterval": _AUTO_STOP_MINUTES,
            "autoDeleteInterval": 0,
        }
        if dockerfile is not None:
            spec["buildInfo"] = {"dockerfileContent": dockerfile}
        elif snapshot := os.environ.get("SIFT_DAYTONA_SNAPSHOT", "").strip():
            spec["snapshot"] = snapshot
        if block_network:
            spec["networkBlockAll"] = True
        elif allow_domains:
            spec["domainAllowList"] = allow_domains
        for key, variable in (
            ("cpu", "SIFT_DAYTONA_CPU"),
            ("memory", "SIFT_DAYTONA_MEMORY_GB"),
            ("disk", "SIFT_DAYTONA_DISK_GB"),
        ):
            if value := os.environ.get(variable, "").strip():
                spec[key] = int(value)
        if target := os.environ.get("SIFT_DAYTONA_TARGET", "").strip():
            spec["target"] = target
        _request("POST", f"{_API}/sandbox", json.dumps(spec).encode())
        self._wait_until_started()

    def _wait_until_started(self) -> None:
        deadline = time.monotonic() + _IMAGE_BUILD_SECS
        while True:
            info = json.loads(_request("GET", f"{_API}/sandbox/{self.name}", tries=5))
            state = info.get("state")
            if state == "started":
                self._toolbox = f"{info['toolboxProxyUrl'].rstrip('/')}/{info['id']}"
                return
            if state in ("error", "build_failed", "destroyed", "destroying", "stopped"):
                reason = info.get("errorReason") or "no reason given"
                raise DaytonaError(f"the sandbox ended as {state!r}: {reason}")
            if time.monotonic() > deadline:
                raise DaytonaError(f"the sandbox was still {state!r} after {_IMAGE_BUILD_SECS}s")
            time.sleep(_POLL_SECS)

    def sh(self, script: str, *, timeout: int = 120, tries: int = 1) -> str:
        """What a short shell script prints. Raises when it fails."""
        call = {"command": f"sh -c {shlex.quote(script)}", "timeout": timeout}
        answer = json.loads(
            _request(
                "POST",
                f"{self._toolbox}/process/execute",
                json.dumps(call).encode(),
                tries=tries,
                timeout=timeout + 30,
            )
        )
        if answer.get("exitCode") != 0:
            said = str(answer.get("result", ""))[-600:]
            raise DaytonaError(f"a command failed in the sandbox: {said}")
        return str(answer.get("result", ""))

    def upload(self, path: str, content: bytes) -> None:
        boundary = uuid.uuid4().hex
        body = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="file"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
        _request(
            "POST",
            f"{self._toolbox}/files/upload-v2?{urllib.parse.urlencode({'path': path})}",
            body,
            content_type=f"multipart/form-data; boundary={boundary}",
            tries=3,
            timeout=600,
        )

    def download(self, path: str) -> bytes:
        query = urllib.parse.urlencode({"path": path})
        return _request("GET", f"{self._toolbox}/files/download?{query}", tries=3, timeout=600)

    def run(
        self,
        argv: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        time_limit: int | None = None,
        out: Any = None,
        err: Any = None,
    ) -> int:
        """Run a command that may take hours, and pass on what it prints while it runs.

        The command runs in the background and its output is fetched piece by piece: a
        single request would have to stay open for as long as the agent works.
        """
        job = f"{_REMOTE}/job"
        exports = "".join(f"export {name}={shlex.quote(value)}\n" for name, value in env.items())
        limit = f"timeout -k 10 {time_limit} " if time_limit is not None else ""
        self.sh(f"rm -rf {job} && mkdir -p -m 700 {job}")
        self.upload(
            f"{job}/run.sh",
            f"rm -f {job}/run.sh\n{exports}cd {shlex.quote(cwd)} || exit 97\n"
            f"{limit}{shlex.join(argv)}\n".encode(),
        )
        self.sh(
            f"cd {job} && : > out && : > err && "
            "(setsid sh -c 'echo $$ > pid; sh ./run.sh > out 2> err < /dev/null; "
            "echo $? > code.part; mv code.part code' > /dev/null 2>&1 &)"
        )
        seen = {"out": 0, "err": 0}
        while True:
            # The exit code is read first, so that with a code the output is complete.
            code, *pieces = self.sh(
                f"cd {job}; cat code 2>/dev/null | tr -d '\\n'; "
                + "".join(
                    f"printf '|'; tail -c +{seen[name] + 1} {name} | "
                    f"head -c {_MAX_OUTPUT_PER_POLL} | base64 | tr -d '\\n'; "
                    for name in seen
                ),
                tries=8,
            ).strip().split("|")
            more = False
            for name, stream, piece in zip(seen, (out, err), pieces, strict=True):
                printed = base64.b64decode(piece)
                seen[name] += len(printed)
                more = more or len(printed) == _MAX_OUTPUT_PER_POLL
                if stream is not None and printed:
                    stream.write(printed)
                    stream.flush()
            if code and not more:
                # What the command left running could still change files.
                self.sh(f"kill -KILL -- -$(cat {job}/pid) 2>/dev/null; true")
                return int(code)
            if not more:
                time.sleep(_POLL_SECS)

    def delete(self) -> None:
        try:
            _request("DELETE", f"{_API}/sandbox/{self.name}", timeout=4)
        except DaytonaError as exc:
            # 404: it was never made, or stopped and deleted itself.
            if "HTTP 404" not in str(exc):
                print(f"could not delete the sandbox {self.name}: {exc}", file=sys.stderr)


def sandbox_name(*parts: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", "-".join(("sift", *parts)).lower()).strip("-")
    return f"{cleaned[:50]}-{uuid.uuid4().hex[:8]}"


def dockerfile_for(image: str) -> str:
    extra = os.environ.get("SIFT_DAYTONA_IMAGE_RUN", "").strip()
    return f"FROM {image}\n" + (f"RUN {extra}\n" if extra else "")


# --- Workspace copied in and out -------------------------------------------------------------


def _packed(root: Path) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for entry in sorted(root.iterdir(), key=lambda path: path.name):
            archive.add(entry, arcname=entry.name)
    return buffer.getvalue()


def _copy_workspace_in(sandbox: Sandbox, workspace: Path) -> None:
    sandbox.upload(f"{_REMOTE}/in.tgz", _packed(workspace))
    sandbox.sh(f"tar -xzf {_REMOTE}/in.tgz -C {_REMOTE_WORK} && rm {_REMOTE}/in.tgz", timeout=600)


def _copy_workspace_out(sandbox: Sandbox, workspace: Path) -> None:
    sandbox.sh(f"tar -czf {_REMOTE}/out.tgz -C {_REMOTE_WORK} .", timeout=600)
    _replace_with_archive(sandbox.download(f"{_REMOTE}/out.tgz"), workspace)


def _replace_with_archive(data: bytes, dest: Path) -> None:
    """Put an archive the agent could write in the workspace's place. Refuses one with a
    path or a link that leads out of it."""
    root = dest.resolve()

    def is_inside(path: Path) -> bool:
        return path.resolve().is_relative_to(root)

    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        members = [m for m in archive.getmembers() if m.name not in ("", ".", "./")]
        for member in members:
            target = root / member.name
            if not is_inside(target):
                raise DaytonaError(f"refused a path outside the workspace: {member.name!r}")
            linked_to = (
                target.parent / member.linkname if member.issym() else root / member.linkname
            )
            if (member.issym() or member.islnk()) and not is_inside(linked_to):
                raise DaytonaError(f"refused a link out of the workspace: {member.name!r}")
        # Emptied first, so that a file the agent deleted is gone here too.
        for child in root.iterdir():
            if child.name == ".git":
                continue
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
        for member in members:
            target = root / member.name
            # Git's object files are read-only, which on Windows keeps them from being replaced.
            if not member.isdir() and (target.is_file() or target.is_symlink()):
                if not target.is_symlink():
                    target.chmod(0o600)
                target.unlink()
            if hasattr(tarfile, "data_filter"):
                archive.extract(member, path=root, filter="data")
            else:
                archive.extract(member, path=root)


# --- Work done in the image's own checkout ---------------------------------------------------

# With an index of its own, so the agent's staged changes stay as they are. Prints a tree id.
_SNAPSHOT_TREE = (
    f"export GIT_INDEX_FILE={_REMOTE}/index; rm -f $GIT_INDEX_FILE; "
    "git -c safe.directory='*' read-tree {base} && git -c safe.directory='*' add -A && "
    "git -c safe.directory='*' write-tree"
)


def _snapshot_tree(sandbox: Sandbox, workdir: str, base: str) -> str:
    script = f"cd {shlex.quote(workdir)} && {_SNAPSHOT_TREE.format(base=base)}"
    return sandbox.sh(script, timeout=600).strip().splitlines()[-1]


def _changes_as_patch(sandbox: Sandbox, workdir: str, base: str, before: str) -> bytes:
    """What the command changed, as a patch on the commit `base`.

    An image can differ from its commit where a build step changed files. Those files are
    left out, unless the command changed them too.
    """
    # ponytail: trusts the image's .git, which the agent can break. The trial is then lost as
    # an infra error; keep a copy of .git outside the checkout if that ever happens.
    after = _snapshot_tree(sandbox, workdir, base)
    if after == before:
        return b""
    git = "git -c safe.directory='*'"
    enter = f"cd {shlex.quote(workdir)} && export GIT_INDEX_FILE={_REMOTE}/index"
    sandbox.sh(
        f"{enter} && {git} diff-tree -r -z --no-renames --raw {before} {after} > {_REMOTE}/changed",
        timeout=600,
    )
    # Pairs of ":100644 100755 <old id> <new id> M" and a path.
    fields = sandbox.download(f"{_REMOTE}/changed").split(b"\0")
    entries = []
    for details, path in zip(fields[::2], fields[1::2], strict=False):
        _, mode, _, blob, _ = details.split(b" ")
        entries.append(mode + b" " + blob + b"\t" + path + b"\0")
    sandbox.upload(f"{_REMOTE}/entries", b"".join(entries))
    sandbox.sh(
        f"{enter} && rm -f $GIT_INDEX_FILE && {git} read-tree {base} && "
        f"{git} update-index -z --index-info < {_REMOTE}/entries && "
        f"{git} diff --cached --binary --no-renames --no-ext-diff --no-textconv {base} "
        f"> {_REMOTE}/patch",
        timeout=600,
    )
    return sandbox.download(f"{_REMOTE}/patch")


def _apply_patch(patch: bytes, workspace: Path) -> None:
    if not patch.strip():
        return
    applied = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", "-"], cwd=workspace, input=patch, capture_output=True
    )
    if applied.returncode != 0:
        said = applied.stderr.decode("utf-8", "replace")[:600]
        raise DaytonaError(
            f"the agent's changes do not fit the task's workspace, which has to hold the same "
            f"files as the image: {said}"
        )


# --- The wrapper -----------------------------------------------------------------------------


def _forwarded_env() -> dict[str, str]:
    asked_for = {name.strip() for name in os.environ.get("SIFT_PASSTHROUGH_ENV", "").split(",")}
    env = {
        name: value
        for name, value in os.environ.items()
        if (name.startswith("SIFT_") or name in asked_for) and name not in _NOT_FORWARDED
    }
    return {**env, "SIFT_RUN_DIR": _REMOTE_RUN}


def _task_keys() -> tuple[str, str]:
    """The task's `sandbox_image` and `sandbox_workdir`, empty when it has none."""
    try:
        task = json.loads(os.environ.get("SIFT_TASK_JSON") or "{}")
    except ValueError:
        return "", ""
    extra = {**task, **(task.get("extra") or {})}
    return str(extra.get("sandbox_image") or ""), str(extra.get("sandbox_workdir") or "")


def _with_runner_copied_in(sandbox: Sandbox, argv: list[str]) -> list[str]:
    script = Path(argv[0])
    if not script.is_file() or not script.read_bytes().startswith(b"#!"):
        return argv
    there = f"{_REMOTE}/{script.name}"
    sandbox.upload(there, script.read_bytes())
    sandbox.sh(f"chmod 755 {shlex.quote(there)}")
    return [there, *argv[1:]]


def _bring_runner_files_back(sandbox: Sandbox, run_dir: Path) -> None:
    for name in _RUNNER_FILES:
        there = f"{_REMOTE_RUN}/{name}"
        size = sandbox.sh(f"[ -f {there} ] && [ ! -L {there} ] && wc -c < {there} || echo 0").strip()
        if 0 < int(size) <= _MAX_RUNNER_FILE_BYTES:
            (run_dir / name).write_bytes(sandbox.download(there))


def _run_in_sandbox(mode: str, workspace: Path, run_dir: Path | None, argv: list[str]) -> int:
    is_runner = mode == "runner"
    image, workdir = _task_keys()
    if workdir and not image:
        raise DaytonaError("the task has sandbox_workdir and no sandbox_image")
    works_in_image = is_runner and bool(workdir)
    limit = os.environ.get("SIFT_DAYTONA_TIMEOUT", "").strip()
    with Sandbox(sandbox_name(os.environ.get("SIFT_TRIAL", ""), mode)) as sandbox:
        sandbox.start(
            dockerfile=dockerfile_for(image) if image else None,
            block_network=not is_runner,
            allow_domains=os.environ.get("SIFT_DAYTONA_ALLOW_DOMAINS", "").strip(),
        )
        sandbox.sh(f"mkdir -p {_REMOTE_WORK} {_REMOTE_RUN}")
        base = before = ""
        if works_in_image:
            find_base = f"cd {shlex.quote(workdir)} && git -c safe.directory='*' rev-parse HEAD"
            base = sandbox.sh(find_base).strip()
            before = _snapshot_tree(sandbox, workdir, base)
        else:
            _copy_workspace_in(sandbox, workspace)
        if is_runner:
            argv = _with_runner_copied_in(sandbox, argv)
        cwd = workdir if works_in_image else _REMOTE_WORK
        code = sandbox.run(
            argv,
            cwd=cwd,
            env={**_forwarded_env(), "SIFT_WORKSPACE": cwd},
            time_limit=int(limit) if limit else None,
            out=sys.stdout.buffer,
            err=sys.stderr.buffer,
        )
        if limit and code == _TIMED_OUT:
            print(f"the command reached its time limit of {limit}s in the sandbox", file=sys.stderr)
        if is_runner:
            if run_dir is not None:
                _bring_runner_files_back(sandbox, run_dir)
            if works_in_image:
                _apply_patch(_changes_as_patch(sandbox, workdir, base, before), workspace)
            else:
                _copy_workspace_out(sandbox, workspace)
        return code


def _cleanup_all() -> int:
    query = urllib.parse.urlencode({"labels": json.dumps(_LABELS), "limit": 100})
    listed = json.loads(_request("GET", f"{_API}/sandbox?{query}", tries=3))
    for item in listed.get("items", []):
        # Looked at again here: a filter the API did not understand would list them all.
        if (item.get("labels") or {}).get("sift.managed") == "true":
            Sandbox(item["id"]).delete()
    return 0


def _parse(args: list[str]) -> tuple[str, Path, Path | None, list[str]] | str:
    """The mode, workspace, run directory and command, or what is wrong with them."""
    options = {"--mode": "runner", "--workspace": "", "--run-dir": ""}
    argv: list[str] = []
    while args:
        word, *args = args
        if word == "--":
            argv = args
            break
        if word not in options or not args:
            return f"Unknown arg: {word}"
        options[word], *args = args
    workspace = options["--workspace"]
    if options["--mode"] not in ("runner", "checker"):
        return f"Unsupported mode: {options['--mode']!r}"
    if not workspace or not Path(workspace).is_dir():
        return f"Workspace directory not found: {workspace!r}"
    if not argv:
        return "Missing command after '--'"
    run_dir = Path(options["--run-dir"]) if options["--run-dir"] else None
    return options["--mode"], Path(workspace).resolve(), run_dir, argv


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not os.environ.get("DAYTONA_API_KEY"):
        print("DAYTONA_API_KEY is not set", file=sys.stderr)
        return EX_TEMPFAIL
    # sift ends this process with SIGTERM, on Windows with SIGBREAK. As an exception it leaves
    # the `with` block below, which deletes the sandbox.
    for name in ("SIGTERM", "SIGINT", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda number, _: sys.exit(128 + number))
    try:
        if args == ["--cleanup"]:
            return _cleanup_all()
        parsed = _parse(args)
        if isinstance(parsed, str):
            print(parsed, file=sys.stderr)
            return EX_TEMPFAIL
        return _run_in_sandbox(*parsed)
    # The archive and the answers come from the sandbox, and tarfile leaks KeyError and others
    # on a malformed one. Any escape would exit 1, which sift blames on the agent.
    except Exception as exc:  # noqa: BLE001
        print(f"Daytona sandbox: {exc}", file=sys.stderr)
        return EX_TEMPFAIL


if __name__ == "__main__":
    raise SystemExit(main())
