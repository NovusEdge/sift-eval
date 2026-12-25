import type { EvalEntry } from "../api"

/** The eval that ran last comes first; those that never ran follow by name. */
export function byLastRun(evals: readonly EvalEntry[]): EvalEntry[] {
  return [...evals].sort(
    (a, b) =>
      (b.last_run_at ?? "").localeCompare(a.last_run_at ?? "") ||
      (a.name ?? "").localeCompare(b.name ?? "")
  )
}

/** The eval's name, or its folder's where `eval.toml` could not give one. */
export function evalTitle({ name, path }: EvalEntry): string {
  // The server's path, which has backslashes on Windows.
  return name ?? path.split(/[\\/]/).filter(Boolean).at(-1) ?? path
}
