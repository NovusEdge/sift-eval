#!/usr/bin/env python3
"""Portable Incus sandbox wrapper for sift (cross-OS).

Usage:
  incus.py --mode <runner|checker> --workspace <ws> --run-dir <dir> -- <cmd...>
  incus.py --cleanup   (sweeps any orphaned sift-managed instances)
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys

EX_TEMPFAIL = 75
DEFAULT_CHECKER_IMAGE = "images:ubuntu/24.04"


def _sanitize_instance_name(trial: str, mode: str, pid: int) -> str:
    def _clean(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")

    clean_mode = _clean(mode) or "runner"
    prefix = "sift-"
    suffix = f"-{clean_mode}-{pid}"
    max_trial = 63 - len(prefix) - len(suffix)
    clean_trial = _clean(trial) or "local"
    if max_trial > 0:
        clean_trial = clean_trial[:max_trial].rstrip("-") or "local"[:max_trial]
        return f"{prefix}{clean_trial}{suffix}"
    return f"{prefix}{clean_mode}-{pid}"[:63].rstrip("-")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    incus_bin = shutil.which("incus")
    if not incus_bin:
        print("incus not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    if args and args[0] == "--cleanup":
        ls = subprocess.run(
            [incus_bin, "list", "--format", "csv", "-c", "n", "user.sift.managed=true"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        names = [line.strip() for line in ls.stdout.splitlines() if line.strip()]
        if names:
            subprocess.run(
                [incus_bin, "delete", "--force", *names],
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

    if mode not in ("runner", "checker"):
        print(f"Unknown mode: {mode}", file=sys.stderr)
        return EX_TEMPFAIL

    if not cmd:
        print("No command specified after --", file=sys.stderr)
        return EX_TEMPFAIL

    if mode == "runner" and not os.environ.get("SIFT_INCUS_IMAGE"):
        print(
            f"SIFT_INCUS_IMAGE is required in runner mode (default {DEFAULT_CHECKER_IMAGE} has no agent CLI)",
            file=sys.stderr,
        )
        return EX_TEMPFAIL

    image = os.environ.get("SIFT_INCUS_IMAGE") or DEFAULT_CHECKER_IMAGE
    cpus = os.environ.get("SIFT_INCUS_CPUS") or "2"
    memory = os.environ.get("SIFT_INCUS_MEMORY") or "2GiB"
    trial_safe = os.environ.get("SIFT_TRIAL") or "local"
    instance_name = _sanitize_instance_name(trial_safe, mode, os.getpid())

    init_args = [
        incus_bin,
        "init",
        image,
        instance_name,
        "--ephemeral",
    ]
    if os.environ.get("SIFT_INCUS_VM") == "1":
        init_args.append("--vm")
    init_args.extend(
        [
            "-c",
            "user.sift.managed=true",
            "-c",
            f"limits.cpu={cpus}",
            "-c",
            f"limits.memory={memory}",
        ]
    )

    shift_args = ["shift=true"] if os.environ.get("SIFT_INCUS_SHIFT") == "1" else []
    setup_steps: list[list[str]] = [
        init_args,
        [
            incus_bin,
            "config",
            "device",
            "add",
            instance_name,
            "work",
            "disk",
            f"source={workspace}",
            "path=/work",
            *shift_args,
        ],
        [
            incus_bin,
            "config",
            "device",
            "add",
            instance_name,
            "siftrun",
            "disk",
            f"source={run_dir}",
            "path=/sift-run",
            *shift_args,
        ],
    ]
    if mode == "checker":
        setup_steps.append(
            [incus_bin, "config", "device", "add", instance_name, "eth0", "none"]
        )
    setup_steps.append([incus_bin, "start", instance_name])

    exec_args = [
        incus_bin,
        "exec",
        instance_name,
        "--cwd",
        "/work",
        "--env",
        "SIFT_WORKSPACE=/work",
        "--env",
        "SIFT_RUN_DIR=/sift-run",
    ]

    forwarded: set[str] = {"SIFT_WORKSPACE", "SIFT_RUN_DIR"}

    # Forward all SIFT_* variables (except overridden container paths)
    for k in sorted(os.environ):
        if k in forwarded:
            continue
        if k.startswith("SIFT_"):
            exec_args.extend(["--env", f"{k}={os.environ[k]}"])
            forwarded.add(k)

    # Forward configured passthrough env vars (API keys, etc.)
    passthrough = os.environ.get("SIFT_PASSTHROUGH_ENV", "")
    if passthrough:
        for raw_k in passthrough.split(","):
            k = raw_k.strip()
            if k and k not in forwarded and k in os.environ:
                exec_args.extend(["--env", f"{k}={os.environ[k]}"])
                forwarded.add(k)

    exec_args.append("--")
    exec_args.extend(cmd)

    proc: subprocess.Popen[bytes] | None = None
    cleaned = False

    def _cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        subprocess.run(
            [incus_bin, "delete", "--force", instance_name],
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
        for step in setup_steps:
            proc = subprocess.Popen(step, stdout=subprocess.DEVNULL)
            if proc.wait() != 0:
                return EX_TEMPFAIL
        proc = subprocess.Popen(exec_args)
        return proc.wait()
    finally:
        _cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
