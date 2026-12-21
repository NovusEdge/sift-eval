# CLI Reference

- `sift init <dir> [--template coding-agent|python-agent] [--force]` — Scaffold a new evaluation suite.
- `sift run <suite> [-c config ...] [-t task ...] [-m model] [-n N] [-j JOBS] [-g [grader]]` — Execute isolated trials and optionally grade them.
- `sift grade <suite> [--grader name] [-c config ...] [-t task ...] [--regrade] [-j JOBS]` — Grade or offline-regrade frozen trials.
- `sift report <suite> [--grader name] [-k K] [--format text|json|markdown]` — Summarize pass rates, exact combinatorial `pass@k` / `pass^k`, CPST, and p50/p95 duration.
- `sift gate <suite> [--grader name] [--min-pass F] [--min-trials N] [--baseline file] [--max-regression F]` — Fail-closed CI threshold and regression gate.
- `sift inspect <trial_dir>` — Inspect a single frozen trial and its grades in the terminal.
- `sift compare <suite> --config-a A --config-b B [--provider vertex|ollama|system_one] ...` — Order-swapped pairwise A/B comparison.
- `sift serve <suite> [--host 127.0.0.1] [--port 8765] [--grader name]` — Launch the local stdlib web UI for diffs, traces, and human review.
