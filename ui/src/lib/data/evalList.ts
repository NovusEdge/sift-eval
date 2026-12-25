import type { EvalEntry, EvalList } from "../api"
import { evalPath } from "../route"

/** Whether there is a home to show: several evals, or a folder to create one in. */
export function hasHome({ evals, new_eval_folders }: EvalList): boolean {
  return evals.length > 1 || new_eval_folders.length > 0
}

/**
 * Where an address without an eval goes: into the eval when one is served, at the same
 * screen, and to the home when several are. Null where it stays. "/" stays wherever there
 * is a home, so that its button can be reached with one eval in the folder.
 */
export function redirectFrom(
  pathname: string,
  list: EvalList | null
): string | null {
  if (!list) return null
  const only = list.evals.length === 1 ? list.evals[0].name : null
  if (only !== null && (pathname !== "/" || !hasHome(list))) {
    return evalPath(only, pathname)
  }
  return pathname === "/" ? null : "/"
}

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
