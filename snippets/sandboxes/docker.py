#!/usr/bin/env python3
"""Portable Docker sandbox wrapper for sift (cross-OS).

Usage:
  docker.py --mode <runner|checker> --workspace <ws> --run-dir <dir> -- <cmd...>
  docker.py --cleanup   (sweeps any orphaned sift-managed containers)
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys

EX_TEMPFAIL = 75


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    docker_bin = shutil.which("docker")
    if not docker_bin:
        print("docker not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    if args and args[0] == "--cleanup":
        ps = subprocess.run(
            [docker_bin, "ps", "-aq", "--filter", "label=sift.managed=true"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        ids = [line.strip() for line in ps.stdout.splitlines() if line.strip()]
        if ids:
            subprocess.run(
                [docker_bin, "rm", "-f", *ids],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        return 0

    mode = "runner"
    workspace = ""
    run_dir = ""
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
            run_dir = args[i + 1]
            i += 2
        elif tok == "--":
            cmd = args[i + 1 :]
            break
        else:
            print(f"Unknown arg: {tok}", file=sys.stderr)
            return EX_TEMPFAIL

    if mode == "runner" and not os.environ.get("SIFT_DOCKER_IMAGE"):
        print(
            "SIFT_DOCKER_IMAGE is required in runner mode (default python:3.12-slim has no agent CLI)",
            file=sys.stderr,
        )
        return EX_TEMPFAIL

    image = os.environ.get("SIFT_DOCKER_IMAGE") or "python:3.12-slim"
    cpus = os.environ.get("SIFT_DOCKER_CPUS") or "2"
    memory = os.environ.get("SIFT_DOCKER_MEMORY") or "2g"
    trial_safe = os.environ.get("SIFT_TRIAL") or "local"
    container_name = f"sift-{trial_safe}-{mode}-{os.getpid()}"

    docker_args = [
        docker_bin,
        "run",
        "--rm",
        "--name",
        container_name,
        "--label",
        "sift.managed=true",
    ]
    if hasattr(os, "getuid") and hasattr(os, "getgid"):
        docker_args.extend(["--user", f"{os.getuid()}:{os.getgid()}"])
    docker_args.extend(
        [
            "--cpus",
            cpus,
            "--memory",
            memory,
            "-v",
            f"{workspace}:/work",
            "-v",
            f"{run_dir}:/sift-run",
            "-w",
            "/work",
            "-e",
            "SIFT_WORKSPACE=/work",
            "-e",
            "SIFT_RUN_DIR=/sift-run",
        ]
    )

    if mode == "checker":
        docker_args.append("--network=none")

    # Forward all SIFT_* variables (except overridden container paths)
    for k in sorted(os.environ):
        if k in ("SIFT_WORKSPACE", "SIFT_RUN_DIR"):
            continue
        if k.startswith("SIFT_"):
            docker_args.extend(["-e", k])

    # Forward configured passthrough env vars (API keys, etc.)
    passthrough = os.environ.get("SIFT_PASSTHROUGH_ENV", "")
    if passthrough:
        for raw_k in passthrough.split(","):
            k = raw_k.strip()
            if k and k in os.environ:
                docker_args.extend(["-e", k])

    docker_args.append(image)
    docker_args.extend(cmd)

    proc: subprocess.Popen[bytes] | None = None

    def _cleanup() -> None:
        subprocess.run(
            [docker_bin, "rm", "-f", container_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

    def _on_signal(signum: int, _frame: object) -> None:
        if proc is not None and proc.poll() is None:
            proc.terminate()
        _cleanup()
        raise SystemExit(128 + signum)

    # SIGBREAK is how sift stops a timed-out process group on Windows.
    for sig_name in ("SIGTERM", "SIGINT", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            signal.signal(sig, _on_signal)

    try:
        proc = subprocess.Popen(docker_args)
        return proc.wait()
    finally:
        _cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
