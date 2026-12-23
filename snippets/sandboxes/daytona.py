#!/usr/bin/env python3
"""Portable Daytona cloud sandbox wrapper for sift (cross-OS, zero dependencies).

Runs untrusted runner/checker commands inside an ephemeral remote Daytona sandbox
with zero local containers. Syncs the workspace in and out over `daytona sandbox exec`.

Usage:
  daytona.py --mode <runner|checker> --workspace <ws> --run-dir <dir> -- <cmd...>
  daytona.py --cleanup   (deletes any orphaned sift-managed Daytona sandboxes)

Optional environment variables:
  SIFT_DAYTONA_SNAPSHOT  Snapshot name (default: Daytona account default)
  SIFT_DAYTONA_CPU       vCPU count (e.g. "2")
  SIFT_DAYTONA_MEMORY    Memory in MB (e.g. "2048")
  SIFT_DAYTONA_TARGET    Target region (e.g. "eu", "us")
  SIFT_DAYTONA_TIMEOUT   Per-command timeout in seconds (default: 0 / harness-managed)
"""

from __future__ import annotations

import base64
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
from pathlib import Path

EX_TEMPFAIL = 75
_REMOTE_WORK = "/tmp/sift-work"
_REMOTE_RUN = "/tmp/sift-run"
_B64_CHUNK = 48_000  # conservative per-exec argv chunk size across OSes
# Host-specific paths/identity break remote container init (e.g. non-existent $HOME).
_SKIP_REMOTE_ENV = frozenset(
    {
        "HOME",
        "USER",
        "LOGNAME",
        "PATH",
        "PWD",
        "SHELL",
        "TMPDIR",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_DATA_HOME",
        "SIFT_WORKSPACE",
        "SIFT_RUN_DIR",
    }
)


def _sanitize_name(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", raw.lower()).strip("-")
    if not cleaned:
        cleaned = "sift"
    if not cleaned[0].isalnum():
        cleaned = f"s{cleaned}"
    return cleaned[:63].rstrip("-") or "sift"


def _pack_dir_b64(root: Path) -> str:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for entry in sorted(root.iterdir(), key=lambda p: p.name):
            tf.add(entry, arcname=entry.name, recursive=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _safe_extract_tar_gz(data: bytes, dest: Path) -> None:
    """Extract tar.gz bytes into dest while rejecting path/symlink escapes."""
    dest_resolved = dest.resolve()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        members = tf.getmembers()
        for m in members:
            if m.name in ("", ".", "./"):
                continue
            target = (dest_resolved / m.name).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise ValueError(f"Refusing path traversal in sandbox tar: {m.name!r}")
            if m.issym():
                link_target = (target.parent / m.linkname).resolve()
                if link_target != dest_resolved and dest_resolved not in link_target.parents:
                    raise ValueError(f"Refusing symlink escape in sandbox tar: {m.name!r} -> {m.linkname!r}")
            elif m.islnk():
                link_target = (dest_resolved / m.linkname).resolve()
                if link_target != dest_resolved and dest_resolved not in link_target.parents:
                    raise ValueError(f"Refusing hardlink escape in sandbox tar: {m.name!r} -> {m.linkname!r}")
        # Clear existing non-.git entries so file deletions in the sandbox reflect on host.
        for child in list(dest_resolved.iterdir()):
            if child.name == ".git":
                continue
            try:
                if child.is_symlink() or child.is_file():
                    child.unlink()
                elif child.is_dir():
                    shutil.rmtree(child)
            except OSError as exc:
                raise RuntimeError(f"Failed clearing {child}: {exc}") from exc
        extract_kwargs: dict[str, object] = {"path": dest_resolved, "set_attrs": True}
        if hasattr(tarfile, "data_filter"):
            extract_kwargs["filter"] = "data"
        for m in members:
            if m.name in ("", ".", "./"):
                continue
            target = (dest_resolved / m.name).resolve()
            # Git object files are 0444 read-only; unlink existing non-dir targets before overwriting.
            if not m.isdir() and (target.is_file() or target.is_symlink()):
                try:
                    if not target.is_symlink():
                        os.chmod(target, 0o600)
                    target.unlink()
                except OSError as exc:
                    raise RuntimeError(f"Failed replacing {target}: {exc}") from exc
            try:
                tf.extract(m, **extract_kwargs)  # type: ignore[arg-type]
            except (OSError, tarfile.TarError) as exc:
                raise RuntimeError(f"Failed extracting {m.name!r}: {exc}") from exc


def _exec_remote(daytona_bin: str, name: str, shell_cmd: str, *, cwd: str | None = None) -> subprocess.CompletedProcess[str]:
    argv = [daytona_bin, "sandbox", "exec", name]
    if cwd:
        argv.extend(["--cwd", cwd])
    argv.extend(["--", shell_cmd])
    return subprocess.run(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _upload_workspace(daytona_bin: str, name: str, workspace: Path) -> bool:
    b64 = _pack_dir_b64(workspace)
    prep = _exec_remote(
        daytona_bin,
        name,
        f"rm -rf {_REMOTE_WORK} {_REMOTE_RUN} /tmp/.sift_in.b64 && mkdir -p {_REMOTE_WORK} {_REMOTE_RUN}",
    )
    if prep.returncode != 0:
        sys.stderr.write(prep.stderr)
        return False

    for i in range(0, len(b64), _B64_CHUNK):
        chunk = b64[i : i + _B64_CHUNK]
        op = ">" if i == 0 else ">>"
        res = _exec_remote(daytona_bin, name, f"printf '%s' {shlex.quote(chunk)} {op} /tmp/.sift_in.b64")
        if res.returncode != 0:
            sys.stderr.write(res.stderr)
            return False

    unpack = _exec_remote(
        daytona_bin,
        name,
        (
            "python3 -c "
            + shlex.quote(
                f"import base64,io,tarfile; "
                f"raw=base64.b64decode(open('/tmp/.sift_in.b64').read()); "
                f"tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz').extractall({_REMOTE_WORK!r})"
            )
            + " && rm -f /tmp/.sift_in.b64"
        ),
    )
    if unpack.returncode != 0:
        sys.stderr.write(unpack.stderr)
        return False
    return True


def _download_workspace(daytona_bin: str, name: str, workspace: Path) -> bool:
    pack_py = (
        "import base64,io,os,tarfile; "
        "buf=io.BytesIO(); "
        "tf=tarfile.open(fileobj=buf,mode='w:gz'); "
        f"root={_REMOTE_WORK!r}; "
        "["
        "tf.add(os.path.join(root,n),arcname=n,recursive=True) "
        "for n in sorted(os.listdir(root))"
        "]; "
        "tf.close(); "
        "print('__SIFT_TAR_BEGIN__'); "
        "print(base64.b64encode(buf.getvalue()).decode('ascii')); "
        "print('__SIFT_TAR_END__')"
    )
    res = _exec_remote(daytona_bin, name, f"python3 -c {shlex.quote(pack_py)}")
    if res.returncode != 0:
        sys.stderr.write(res.stderr)
        return False
    out = res.stdout
    start = out.find("__SIFT_TAR_BEGIN__")
    end = out.find("__SIFT_TAR_END__")
    if start < 0 or end < 0 or end <= start:
        print("Failed to read workspace archive back from Daytona sandbox", file=sys.stderr)
        return False
    payload_b64 = "".join(out[start + len("__SIFT_TAR_BEGIN__") : end].split())
    try:
        raw = base64.b64decode(payload_b64)
        _safe_extract_tar_gz(raw, workspace)
    # The archive comes from the sandbox, and tarfile leaks KeyError, OverflowError and others on
    # a malformed one. Any escape would exit 1, which sift blames on the agent.
    except Exception as exc:  # noqa: BLE001
        print(f"Failed to extract workspace from Daytona sandbox: {exc}", file=sys.stderr)
        return False
    return True


def _cleanup_all(daytona_bin: str) -> int:
    res = subprocess.run(
        [daytona_bin, "sandbox", "list", "-f", "json"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stderr)
        return EX_TEMPFAIL
    try:
        data = json.loads(res.stdout)
    except (json.JSONDecodeError, ValueError):
        return 0
    items = data.get("items", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for item in items:
        if not isinstance(item, dict):
            continue
        labels = item.get("labels")
        if isinstance(labels, dict) and str(labels.get("sift.managed", "")).lower() == "true":
            ident = str(item.get("id") or item.get("name") or "").strip()
            if ident:
                subprocess.run(
                    [daytona_bin, "sandbox", "delete", ident],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    daytona_bin = shutil.which("daytona")
    if not daytona_bin:
        print("daytona not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    if args and args[0] == "--cleanup":
        return _cleanup_all(daytona_bin)

    mode = "runner"
    workspace = ""
    cmd: list[str] = []
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--mode" and i + 1 < len(args):
            mode = args[i + 1]
            i += 2
        elif tok == "--workspace" and i + 1 < len(args):
            workspace = args[i + 1]
            i += 2
        elif tok == "--run-dir" and i + 1 < len(args):
            i += 2
        elif tok == "--":
            cmd = args[i + 1 :]
            break
        else:
            print(f"Unknown arg: {tok}", file=sys.stderr)
            return EX_TEMPFAIL

    if mode not in ("runner", "checker"):
        print(f"Unsupported mode: {mode!r}", file=sys.stderr)
        return EX_TEMPFAIL
    if not workspace or not Path(workspace).is_dir():
        print(f"Workspace directory not found: {workspace!r}", file=sys.stderr)
        return EX_TEMPFAIL
    if not cmd:
        print("Missing command after '--'", file=sys.stderr)
        return EX_TEMPFAIL

    ws_path = Path(workspace).resolve()
    trial_safe = os.environ.get("SIFT_TRIAL") or "local"
    sandbox_name = _sanitize_name(f"sift-{trial_safe}-{mode}-{os.getpid()}")

    create_args = [
        daytona_bin,
        "sandbox",
        "create",
        "--name",
        sandbox_name,
        "-l",
        "sift.managed=true",
        "--auto-delete",
        "0",
        "--auto-stop",
        "5",
    ]
    if mode == "checker":
        create_args.append("--network-block-all")

    snapshot = os.environ.get("SIFT_DAYTONA_SNAPSHOT", "").strip()
    if snapshot:
        create_args.extend(["--snapshot", snapshot])
    cpu = os.environ.get("SIFT_DAYTONA_CPU", "").strip()
    if cpu:
        create_args.extend(["--cpu", cpu])
    memory = os.environ.get("SIFT_DAYTONA_MEMORY", "").strip()
    if memory:
        create_args.extend(["--memory", memory])
    target = os.environ.get("SIFT_DAYTONA_TARGET", "").strip()
    if target:
        create_args.extend(["--target", target])

    env_pairs: dict[str, str] = {
        "SIFT_WORKSPACE": _REMOTE_WORK,
        "SIFT_RUN_DIR": _REMOTE_RUN,
    }
    for k in sorted(os.environ):
        if k in _SKIP_REMOTE_ENV:
            continue
        if k.startswith("SIFT_"):
            env_pairs[k] = os.environ[k]

    passthrough = os.environ.get("SIFT_PASSTHROUGH_ENV", "")
    if passthrough:
        for raw_k in passthrough.split(","):
            k = raw_k.strip()
            if k and k in os.environ and k not in _SKIP_REMOTE_ENV:
                env_pairs[k] = os.environ[k]

    for k, v in env_pairs.items():
        create_args.extend(["-e", f"{k}={v}"])

    attempted_create = False
    proc: subprocess.Popen[bytes] | None = None

    def _cleanup() -> None:
        if not attempted_create:
            return
        subprocess.run(
            [daytona_bin, "sandbox", "delete", sandbox_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

    def _on_signal(signum: int, _frame: object) -> None:
        if proc is not None and proc.poll() is None:
            proc.terminate()
        _cleanup()
        raise SystemExit(128 + signum)

    for sig_name in ("SIGTERM", "SIGINT", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            signal.signal(sig, _on_signal)

    try:
        attempted_create = True
        res_create = subprocess.run(
            create_args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if res_create.returncode != 0:
            if res_create.stderr:
                sys.stderr.write(res_create.stderr)
            return EX_TEMPFAIL

        if not _upload_workspace(daytona_bin, sandbox_name, ws_path):
            return EX_TEMPFAIL

        exec_args = [daytona_bin, "sandbox", "exec", sandbox_name, "--cwd", _REMOTE_WORK]
        timeout_val = os.environ.get("SIFT_DAYTONA_TIMEOUT", "").strip()
        if timeout_val:
            exec_args.extend(["--timeout", timeout_val])
        # Daytona CLI joins exec args into a remote shell command; pass one shlex-joined string.
        exec_args.extend(["--", shlex.join(cmd)])

        proc = subprocess.Popen(exec_args)
        rc = proc.wait()

        if mode == "runner":
            if not _download_workspace(daytona_bin, sandbox_name, ws_path):
                return EX_TEMPFAIL

        return rc
    finally:
        _cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
