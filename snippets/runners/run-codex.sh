#!/usr/bin/env bash
set -uo pipefail

# Portable sift runner for OpenAI Codex CLI.
# Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.

command -v codex >/dev/null 2>&1 || { echo "codex not found on PATH" >&2; exit 75; }
if [[ -z "${OPENAI_API_KEY:-}" && ! -d "${HOME:-}/.codex" ]]; then
  echo "Missing OPENAI_API_KEY and ~/.codex credentials" >&2
  exit 75
fi

STDOUT_TMP="$(mktemp)"
STDERR_TMP="$(mktemp)"
trap 'rm -f "$STDOUT_TMP" "$STDERR_TMP"' EXIT

ARGS=(exec --json --ephemeral --sandbox "${SIFT_CODEX_SANDBOX:-workspace-write}")
if [[ -n "${SIFT_MODEL:-}" ]]; then
  ARGS+=(--model "$SIFT_MODEL")
fi
ARGS+=("$SIFT_PROMPT")

codex "${ARGS[@]}" >"$STDOUT_TMP" 2>"$STDERR_TMP"
RC=$?
cat "$STDOUT_TMP"
cat "$STDERR_TMP" >&2

TRANSIENT_RE='((HTTP[/ ]+(1\.[01] )?|status[_ ]?(code)?[ :=]+|error[_ ]?(code)?[ :=]+)(401|403|429|502|503)\b|rate[_ -]?limit|too many requests|overloaded_error|invalid[_ -]?api[_ -]?key|authentication[_ -]?error|unauthorized|oauth.{0,20}(expired|invalid|failed)|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|could not resolve host)'
if [[ $RC -ne 0 ]]; then
  if grep -Eqi "$TRANSIENT_RE" "$STDERR_TMP" "$STDOUT_TMP"; then
    exit 75
  fi
fi
exit "$RC"
