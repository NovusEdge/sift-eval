#!/usr/bin/env bash
set -euo pipefail

# Portable Nix devShell wrapper for sift (hermetic toolchain, not an OS sandbox).
# Usage: nix-develop.sh --mode <runner|checker> --workspace <ws> --run-dir <dir> -- <cmd...>

WORKSPACE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode) shift 2 ;;
    --workspace) WORKSPACE="$2"; shift 2 ;;
    --run-dir) shift 2 ;;
    --) shift; break ;;
    *) echo "Unknown arg: $1" >&2; exit 75 ;;
  esac
done

command -v nix >/dev/null 2>&1 || { echo "nix not found on PATH" >&2; exit 75; }
FLAKE="${SIFT_NIX_FLAKE:-$WORKSPACE}"
exec nix develop "$FLAKE" --command "$@"
