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
  if grep -Eqi "$TRANSIENT_RE" "$STDERR_TMP"; then
    exit 75
  fi
  # Inspect only terminal error/turn.failed events from stdout JSONL (never command/tool outputs)
  TERM_ERR="$(python3 - "$STDOUT_TMP" <<'PY' 2>/dev/null || true
import json, sys
out = []
with open(sys.argv[1], encoding="utf-8", errors="replace") as f:
    for line in f:
        s = line.strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        if obj.get("type") in ("error", "turn.failed"):
            for k in ("error", "message"):
                if obj.get(k) is not None:
                    out.append(json.dumps(obj[k]))
print("\n".join(out))
PY
)"
  if [[ -n "$TERM_ERR" ]] && printf '%s\n' "$TERM_ERR" | grep -Eqi "$TRANSIENT_RE"; then
    exit 75
  fi
fi
exit "$RC"
