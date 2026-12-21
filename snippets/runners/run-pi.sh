#!/usr/bin/env bash
set -uo pipefail

# Portable sift runner for Pi coding agent CLI.
# Exits 75 (EX_TEMPFAIL) on missing binary or transient auth/rate-limit/network errors.

command -v pi >/dev/null 2>&1 || { echo "pi not found on PATH" >&2; exit 75; }

STDOUT_TMP="$(mktemp)"
STDERR_TMP="$(mktemp)"
trap 'rm -f "$STDOUT_TMP" "$STDERR_TMP"' EXIT

ARGS=(--mode json --no-session -p "$SIFT_PROMPT")
if [[ -n "${SIFT_MODEL:-}" ]]; then
  ARGS+=(--model "$SIFT_MODEL")
fi

pi "${ARGS[@]}" >"$STDOUT_TMP" 2>"$STDERR_TMP"
RC=$?
cat "$STDOUT_TMP"
cat "$STDERR_TMP" >&2

TRANSIENT_RE='((HTTP[/ ]+(1\.[01] )?|status[_ ]?(code)?[ :=]+|error[_ ]?(code)?[ :=]+)(401|403|429|502|503)\b|rate[_ -]?limit|too many requests|overloaded_error|invalid[_ -]?api[_ -]?key|authentication[_ -]?error|unauthorized|oauth.{0,20}(expired|invalid|failed)|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|could not resolve host)'
if [[ $RC -ne 0 ]]; then
  if grep -Eqi "$TRANSIENT_RE" "$STDERR_TMP"; then
    exit 75
  fi
  # Inspect only terminal error events from stdout JSONL (never toolResult or transcript content)
  TERM_ERR="$(python3 - "$STDOUT_TMP" <<'PY' 2>/dev/null || true
import json, sys
last_asst_err = None
top_errors = []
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
        t = obj.get("type")
        if t == "error":
            top_errors.append(obj)
        elif t == "message_end":
            msg = obj.get("message")
            if isinstance(msg, dict) and msg.get("role") == "assistant":
                if msg.get("stopReason") == "error" and msg.get("errorMessage") is not None:
                    last_asst_err = msg["errorMessage"]
                else:
                    last_asst_err = None
out = []
if last_asst_err is not None:
    out.append(json.dumps(last_asst_err))
for err in top_errors:
    for k in ("error", "message"):
        if err.get(k) is not None:
            out.append(json.dumps(err[k]))
print("\n".join(out))
PY
)"
  if [[ -n "$TERM_ERR" ]] && printf '%s\n' "$TERM_ERR" | grep -Eqi "$TRANSIENT_RE"; then
    exit 75
  fi
fi
exit "$RC"
