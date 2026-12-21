#!/usr/bin/env bash
set -uo pipefail

# Portable sift runner for Claude Code CLI.
# WARNING: bypassPermissions grants full shell and file access on the host.
# Pair with a sandbox wrapper (e.g. snippets/sandboxes/docker.sh) for untrusted repos,
# or override SIFT_CLAUDE_PERMISSION_MODE / SIFT_CLAUDE_ALLOWED_TOOLS.
# Exits 75 (EX_TEMPFAIL) on missing binary, missing auth, or transient 401/403/429/502/503/network errors.

command -v claude >/dev/null 2>&1 || { echo "claude not found on PATH" >&2; exit 75; }
if [[ -z "${ANTHROPIC_API_KEY:-}" && ! -d "${HOME:-}/.claude" ]]; then
  echo "Missing ANTHROPIC_API_KEY and ~/.claude credentials" >&2
  exit 75
fi

STDOUT_TMP="$(mktemp)"
STDERR_TMP="$(mktemp)"
trap 'rm -f "$STDOUT_TMP" "$STDERR_TMP"' EXIT

ARGS=(
  -p "$SIFT_PROMPT"
  --output-format stream-json
  --verbose
  --permission-mode "${SIFT_CLAUDE_PERMISSION_MODE:-bypassPermissions}"
)
if [[ -n "${SIFT_CLAUDE_ALLOWED_TOOLS:-}" ]]; then
  ARGS+=(--allowedTools "$SIFT_CLAUDE_ALLOWED_TOOLS")
fi
if [[ -n "${SIFT_MODEL:-}" ]]; then
  ARGS+=(--model "$SIFT_MODEL")
fi

claude "${ARGS[@]}" >"$STDOUT_TMP" 2>"$STDERR_TMP"
RC=$?
cat "$STDOUT_TMP"
cat "$STDERR_TMP" >&2

TRANSIENT_RE='((HTTP[/ ]+(1\.[01] )?|status[_ ]?(code)?[ :=]+|error[_ ]?(code)?[ :=]+)(401|403|429|502|503)\b|rate[_ -]?limit|too many requests|overloaded_error|invalid[_ -]?api[_ -]?key|authentication[_ -]?error|unauthorized|oauth.{0,20}(expired|invalid|failed)|ECONNREFUSED|ENOTFOUND|ETIMEDOUT|could not resolve host)'
if [[ $RC -ne 0 ]]; then
  if grep -Eqi "$TRANSIENT_RE" "$STDERR_TMP"; then
    exit 75
  fi
  # Inspect only terminal error/result events from stdout JSONL (never tool outputs or transcript text)
  TERM_ERR="$(python3 - "$STDOUT_TMP" <<'PY' 2>/dev/null || true
import json, sys
last_result = None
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
        if t == "result":
            last_result = obj
        elif t == "error":
            top_errors.append(obj)
out = []
if isinstance(last_result, dict) and last_result.get("is_error"):
    for k in ("result", "error", "errors", "subtype", "message"):
        if last_result.get(k) is not None:
            out.append(json.dumps(last_result[k]))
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
