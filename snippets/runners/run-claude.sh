#!/usr/bin/env bash
set -uo pipefail

# Portable sift runner for Claude Code CLI.
# Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.

command -v claude >/dev/null 2>&1 || { echo "claude not found on PATH" >&2; exit 75; }
if [[ -z "${ANTHROPIC_API_KEY:-}" && ! -d "${HOME:-}/.claude" ]]; then
  echo "Missing ANTHROPIC_API_KEY and ~/.claude credentials" >&2
  exit 75
fi

STDERR_TMP="$(mktemp)"
trap 'rm -f "$STDERR_TMP"' EXIT

ARGS=(-p "$SIFT_PROMPT" --output-format stream-json --verbose)
if [[ -n "${SIFT_MODEL:-}" ]]; then
  ARGS+=(--model "$SIFT_MODEL")
fi

claude "${ARGS[@]}" 2>"$STDERR_TMP"
RC=$?
cat "$STDERR_TMP" >&2

if [[ $RC -ne 0 ]]; then
  if grep -Eqi '(401|403|429|502|503|rate[_ -]?limit|invalid[_ -]?api[_ -]?key|authentication|oauth|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|could not resolve host)' "$STDERR_TMP"; then
    exit 75
  fi
fi
exit "$RC"
