#!/usr/bin/env bash
set -uo pipefail

# Portable sift runner for Pi coding agent CLI.
# Exits 75 (EX_TEMPFAIL) on missing binary or transient auth/rate-limit/network errors.

command -v pi >/dev/null 2>&1 || { echo "pi not found on PATH" >&2; exit 75; }

STDERR_TMP="$(mktemp)"
trap 'rm -f "$STDERR_TMP"' EXIT

ARGS=(--mode json -p "$SIFT_PROMPT")
if [[ -n "${SIFT_MODEL:-}" ]]; then
  ARGS+=(--model "$SIFT_MODEL")
fi

pi "${ARGS[@]}" 2>"$STDERR_TMP"
RC=$?
cat "$STDERR_TMP" >&2

if [[ $RC -ne 0 ]]; then
  if grep -Eqi '(401|403|429|502|503|rate[_ -]?limit|unauthorized|authentication|oauth|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|could not resolve host)' "$STDERR_TMP"; then
    exit 75
  fi
fi
exit "$RC"
