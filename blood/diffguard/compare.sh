#!/bin/sh
# Fails if the Blood scanner and sift's Python scanner disagree on a patch.
# usage: compare.sh DIFF_PATCH   (run from this directory, after `blood build diffguard.main -o ./diffguard`)
set -eu
patch=$1
repo=$(git rev-parse --show-toplevel)
py_hits=$(mktemp) blood_hits=$(mktemp)
trap 'rm -f "$py_hits" "$blood_hits"' EXIT

PYTHONPATH="$repo/src" python3 - "$patch" > "$py_hits" <<'EOF'
import json, sys
from sift_eval.checkers.diff_guard import _scan_added_lines
text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
hits = _scan_added_lines(text, extra_patterns=[], allow_patterns=[])
print(json.dumps(hits, separators=(",", ":"), ensure_ascii=False))
EOF
./diffguard "$patch" > "$blood_hits"

if cmp -s "$py_hits" "$blood_hits"; then
    echo "agree: $(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))))' "$py_hits") hits"
else
    echo "DISAGREE"
    python3 - "$py_hits" "$blood_hits" <<'EOF'
import json, sys
py, blood = (json.load(open(p)) for p in sys.argv[1:3])
print(f"python: {len(py)} hits, blood: {len(blood)} hits")
key = lambda h: (h["file"], h["rule"], h["line"])
only_py = [h for h in py if key(h) not in set(map(key, blood))]
only_blood = [h for h in blood if key(h) not in set(map(key, py))]
for label, hits in (("only python", only_py), ("only blood", only_blood)):
    for h in hits[:10]:
        print(f"  {label}: {h}")
EOF
    exit 1
fi
