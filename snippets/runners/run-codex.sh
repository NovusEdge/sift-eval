#!/usr/bin/env bash
set -uo pipefail

# Portable sift runner for OpenAI Codex CLI.
# Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.

command -v codex >/dev/null 2>&1 || { echo "codex not found on PATH" >&2; exit 75; }
if [[ -z "${OPENAI_API_KEY:-}" && ! -d "${HOME:-}/.codex" ]]; then
  echo "Missing OPENAI_API_KEY and ~/.codex credentials" >&2
  exit 75
fi

STDERR_TMP="$(mktemp)"
trap 'rm -f "$STDERR_TMP"' EXIT

ARGS=(exec --json)
if [[ -n "${SIFT_MODEL:-}" ]]; then
  ARGS+=(--model "$SIFT_MODEL")
fi
ARGS+=("$SIFT_PROMPT")

codex "${ARGS[@]}" 2>"$STDERR_TMP"
RC=$?
cat "$STDERR_TMP" >&2

if [[ $RC -ne 0 ]]; then
  if grep -Eqi '(401|403|429|502|503|rate[_ -]?limit|invalid[_ -]?api[_ -]?key|authentication|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|could not resolve host)' "$STDERR_TMP"; then
    exit 75
  fi
fi
exit "$RC"
