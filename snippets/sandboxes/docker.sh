#!/usr/bin/env bash
set -euo pipefail

# Portable Docker sandbox wrapper for sift.
# Usage: docker.sh --mode <runner|checker> --workspace <ws> --run-dir <dir> -- <cmd...>
# Optional: docker.sh --cleanup   (sweeps any orphaned sift-managed containers)

command -v docker >/dev/null 2>&1 || { echo "docker not found on PATH" >&2; exit 75; }

if [[ "${1:-}" == "--cleanup" ]]; then
  ids="$(docker ps -aq --filter label=sift.managed=true)"
  if [[ -n "$ids" ]]; then
    # shellcheck disable=SC2086
    docker rm -f $ids >/dev/null 2>&1 || true
  fi
  exit 0
fi

MODE="runner"
WORKSPACE=""
RUN_DIR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode) MODE="$2"; shift 2 ;;
    --workspace) WORKSPACE="$2"; shift 2 ;;
    --run-dir) RUN_DIR="$2"; shift 2 ;;
    --) shift; break ;;
    *) echo "Unknown arg: $1" >&2; exit 75 ;;
  esac
done

if [[ "$MODE" == "runner" && -z "${SIFT_DOCKER_IMAGE:-}" ]]; then
  echo "SIFT_DOCKER_IMAGE is required in runner mode (default python:3.12-slim has no agent CLI)" >&2
  exit 75
fi
IMAGE="${SIFT_DOCKER_IMAGE:-python:3.12-slim}"
CPUS="${SIFT_DOCKER_CPUS:-2}"
MEMORY="${SIFT_DOCKER_MEMORY:-2g}"
TRIAL_SAFE="${SIFT_TRIAL:-local}"
CONTAINER_NAME="sift-${TRIAL_SAFE}-${MODE}-$$"

cleanup() {
  docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
}
trap cleanup TERM INT EXIT

DOCKER_ARGS=(
  run --rm
  --name "$CONTAINER_NAME"
  --label sift.managed=true
  --user "$(id -u):$(id -g)"
  --cpus "$CPUS"
  --memory "$MEMORY"
  -v "${WORKSPACE}:/work"
  -v "${RUN_DIR}:/sift-run"
  -w /work
  -e "SIFT_WORKSPACE=/work"
  -e "SIFT_RUN_DIR=/sift-run"
)

if [[ "$MODE" == "checker" ]]; then
  DOCKER_ARGS+=(--network=none)
fi

# Forward all SIFT_* variables (except overridden paths)
while IFS= read -r k; do
  case "$k" in
    SIFT_WORKSPACE|SIFT_RUN_DIR) ;;
    SIFT_*) DOCKER_ARGS+=(-e "$k") ;;
  esac
done < <(compgen -e)

# Forward configured passthrough env vars (API keys, etc.)
if [[ -n "${SIFT_PASSTHROUGH_ENV:-}" ]]; then
  IFS=',' read -ra KEYS <<< "$SIFT_PASSTHROUGH_ENV"
  for k in "${KEYS[@]}"; do
    k="${k// /}"
    if [[ -n "$k" && -n "${!k+x}" ]]; then
      DOCKER_ARGS+=(-e "$k")
    fi
  done
fi

docker "${DOCKER_ARGS[@]}" "$IMAGE" "$@" &
CHILD_PID=$!
RC=0
wait "$CHILD_PID" || RC=$?
exit "$RC"
