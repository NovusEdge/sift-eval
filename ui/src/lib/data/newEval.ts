import { ApiError, type EvalEntry, type EvalTemplate } from "../api"
import INIT_FILES from "./initFiles.json"

const MAX_NAME_LENGTH = 64
const NAME = /^[A-Za-z0-9._-]+$/
const DEVICE_NAME = /^(con|prn|aux|nul|(com|lpt)[0-9])(\.|$)/i

/**
 * Why the server would refuse this name, as far as the browser can tell while it is typed.
 * The rules are `new_eval.py`'s. An empty name has no message: there is nothing to correct.
 */
export function nameProblem(
  name: string,
  evals: readonly Pick<EvalEntry, "name">[]
): string | null {
  if (name === "") return null
  if (name.length > MAX_NAME_LENGTH) return "Too long"
  if (/[. ]$/.test(name)) return "Cannot end with a dot or space"
  if (!NAME.test(name) || name === "..") return "Letters digits . _ - only"
  if (DEVICE_NAME.test(name)) return "Reserved on Windows"
  const wanted = name.toLowerCase()
  const isTaken = evals.some((entry) => entry.name?.toLowerCase() === wanted)
  return isTaken ? "Name already used" : null
}

/** Where the form shows why the server refused: under the name, or for the whole form. */
export function createFailure(error: unknown): {
  field: "name" | "form"
  text: string
} {
  const code = error instanceof ApiError ? error.code : null
  const message = error instanceof Error ? error.message : String(error)
  // The browser cannot see a folder that is no eval, so only the server knows this one.
  if (code === "eval_exists")
    return { field: "name", text: "Name already used" }
  if (code === "invalid_name") return { field: "name", text: message }
  return { field: "form", text: message }
}

/** The files the server writes for these choices, which its tests hold this list to. */
export function initFiles(template: EvalTemplate, agent: string): string[] {
  return INIT_FILES[template].map((file) => file.replace("{agent}", agent))
}

/** The separator of a path the server gave, which is a backslash on Windows. */
export const separatorOf = (path: string) => (path.includes("\\") ? "\\" : "/")

/**
 * What the Folder field shows for the folders the server offers, plus the chosen one. A
 * server that offers none has only a path to type, and one that takes no folder has no
 * way to another.
 */
export function folderField(
  offered: readonly string[],
  chosen: string | undefined,
  { canAdd, wantsPath }: { canAdd: boolean; wantsPath: boolean }
) {
  // A folder just added is chosen before the list that offers it has arrived.
  const options =
    chosen === undefined || offered.includes(chosen)
      ? [...offered]
      : [...offered, chosen]
  if (canAdd && (wantsPath || options.length === 0)) {
    return {
      kind: "path",
      options,
      canCancel: options.length > 0,
    } as const
  }
  return {
    kind: options.length > 1 ? "select" : "single",
    options,
    canAdd,
  } as const
}

/** The shape of a path on the server's machine, from one it has given. */
export function pathPlaceholder(sample: string | undefined): string {
  // The server expands `~` on every system.
  if (!sample) return "~/evals"
  const separator = separatorOf(sample)
  return `${sample.slice(0, sample.lastIndexOf(separator))}${separator}…`
}

/** A path's last folder and file, where there is no room for the whole of it. */
export function pathEnd(path: string): string {
  const separator = separatorOf(path)
  const parts = path.split(separator)
  return parts.length > 3
    ? `…${separator}${parts.slice(-2).join(separator)}`
    : path
}

/** `trials` is absent while it loads, which must not show the first-run steps. */
export function isFirstRun(
  trials: readonly unknown[] | null | undefined
): boolean {
  return trials?.length === 0
}

export const isWindowsPath = (path: string) => /^[a-z]:|\\/i.test(path)

/**
 * Quoted where a shell could split or expand it. cmd knows no single quotes, so a value
 * that goes with a Windows path gets double ones.
 */
export function argument(value: string, isWindows = isWindowsPath(value)) {
  if (/^[\p{L}\p{M}\p{N}_\-./\\:]+$/u.test(value)) return value
  return isWindows ? `"${value}"` : `'${value.replaceAll("'", "'\\''")}'`
}

/** What a person runs, or hands to an agent, for an eval that has no trials yet. */
export function firstRunCommands({
  path,
  guide_path,
  run_script_path,
}: Pick<EvalEntry, "path" | "guide_path" | "run_script_path">) {
  return {
    /** The guide file, or the command that prints it where the eval has none. */
    guide: guide_path ?? "sift guide",
    // A python eval is run by its own script, which `sift run` does not start.
    run: run_script_path
      ? `python ${argument(run_script_path)}`
      : `sift run ${argument(path)} -g`,
    report: `sift report ${argument(path)}`,
  }
}
