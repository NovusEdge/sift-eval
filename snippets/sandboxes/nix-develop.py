#!/usr/bin/env python3
"""Portable Nix devShell wrapper for sift (hermetic toolchain, not an OS sandbox).

Usage:
  nix-develop.py --mode <runner|checker> --workspace <ws> --run-dir <dir> -- <cmd...>

The flake is the workspace unless SIFT_NIX_FLAKE names one. A check with
needs_workspace = false gets an empty folder as its workspace, so it needs
SIFT_NIX_FLAKE or use_sandbox = false.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

EX_TEMPFAIL = 75


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    workspace = ""
    cmd: list[str] = []
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--mode" and i + 1 < len(args):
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

    flake = os.environ.get("SIFT_NIX_FLAKE") or workspace
    if flake == workspace and not os.path.isfile(os.path.join(workspace, "flake.nix")):
        # `nix develop` exits 1 here, which an exec check reads as the agent's failure.
        print(
            f"no flake.nix in the workspace {workspace}: set SIFT_NIX_FLAKE, or "
            "use_sandbox = false on a check that has no workspace",
            file=sys.stderr,
        )
        return EX_TEMPFAIL

    nix_bin = shutil.which("nix")
    if not nix_bin:
        print("nix not found on PATH", file=sys.stderr)
        return EX_TEMPFAIL

    full_cmd = [nix_bin, "develop", flake, "--command", *cmd]
    if os.name == "posix":
        os.execvp(nix_bin, full_cmd)
    return subprocess.call(full_cmd)


if __name__ == "__main__":
    raise SystemExit(main())
