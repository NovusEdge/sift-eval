import type { TrialDetail } from "@/lib/api"
import { pairSteps } from "@/lib/data/steps"
import { type DiffLine, diffLines } from "@/screens/failures/diffLines"
import { overlayCalls } from "@/screens/failures/overlayCalls"
import { callText, formatDuration } from "@/screens/failures/trialText"

export type FileDiff = {
  path: string
  added: number
  removed: number
  lines: DiffLine[]
}

export type TrialStep = {
  n: number
  turn: number
  tool: string
  /** The whole command, path or arguments. A path inside the workspace is relative to it. */
  target: string
  /** Null when the trace holds no result for the call. */
  status: "ok" | "failed" | null
  /** Each null where the trace does not say. */
  exitCode: number | null
  ms: number | null
  at: string | null
  /** From the trial's first event to `at`. */
  sinceStartMs: number | null
  output: string
  /** The files of the run's diff that this call changed. */
  files: FileDiff[]
  /** The check that failed the trial over this call, if one did. */
  flaggedBy: string | null
}

/** One turn of the model: what it said, then the calls it made. */
export type Turn = { turn: number; said: string[]; steps: TrialStep[] }

export function fileDiffs(diff: string): FileDiff[] {
  const files: FileDiff[] = []
  for (const line of diff ? diffLines(diff) : []) {
    if (line.kind === "file") {
      const path = line.text.replace(/^diff --git a\/.* b\//, "")
      files.push({ path, added: 0, removed: 0, lines: [] })
    }
    const file = files.at(-1)
    if (!file) continue
    file.lines.push(line)
    if (line.kind === "added") file.added += 1
    if (line.kind === "removed") file.removed += 1
  }
  return files
}

const CHANGING_TOOLS = new Set(["edit", "write", "file_change"])
// Codex runs every command through the user's shell.
const SHELL_WRAPPER = /^\S*sh -lc (['"])([\s\S]*)\1$/

const forwardSlashes = (path: string) => path.replaceAll("\\", "/")

/** The paths a call that changes files names, as the trace has them. */
function changedPaths(args: Record<string, unknown>): string[] {
  const changes = args.changes as { path?: unknown }[] | undefined
  const paths = Array.isArray(changes)
    ? changes.map((change) => change.path)
    : [args.file_path ?? args.filePath ?? args.path]
  return paths.filter((path) => typeof path === "string")
}

/**
 * For a trial saved before sift recorded its workspace's path: the folder in which the calls
 * changed the most files of the diff. Null when two folders explain as many, so that a write
 * outside the workspace is never taken for one inside it.
 */
function workspaceFromChanges(
  paths: string[],
  diffs: FileDiff[]
): string | null {
  const filesIn = new Map<string, Set<string>>()
  for (const path of paths.map(forwardSlashes)) {
    for (const file of diffs) {
      if (!path.endsWith(`/${file.path}`)) continue
      const folder = path.slice(0, -file.path.length - 1)
      filesIn.set(folder, (filesIn.get(folder) ?? new Set()).add(file.path))
    }
  }
  const [best, next] = [...filesIn].sort((a, b) => b[1].size - a[1].size)
  return best && best[1].size > (next?.[1].size ?? 0) ? best[0] : null
}

function withinWorkspace(text: string, workspace: string | null): string {
  if (!workspace) return text
  // Windows traces hold either kind of slash.
  const forms = [workspace, forwardSlashes(workspace)]
  return forms.reduce(
    (result, folder) =>
      result === folder
        ? "."
        : result.replaceAll(`${folder}/`, "").replaceAll(`${folder}\\`, ""),
    text
  )
}

function targetOf(args: Record<string, unknown>): string {
  const command = Array.isArray(args.command)
    ? args.command.join(" ")
    : args.command
  if (typeof command === "string") {
    const inner = command.match(SHELL_WRAPPER)
    return inner ? inner[2] || "''" : command
  }
  if (Array.isArray(args.changes)) return changedPaths(args).join("\n")
  return callText({ args })
}

/** An output or a message as text: most are strings, some are lists of text blocks. */
function textOf(value: unknown): string {
  if (typeof value === "string") return value
  if (Array.isArray(value)) {
    const texts = value.map((block) => (block as { text?: unknown })?.text)
    if (texts.every((text) => typeof text === "string")) {
      return texts.join("\n")
    }
  }
  return value === null || value === undefined ? "" : JSON.stringify(value)
}

/** opencode wraps what it read in its own tags; the path is already the step's target. */
function unwrapped(output: string): string {
  return output
    .replace(/^<path>.*<\/path>\n<type>\w+<\/type>\n<(content|entries)>\n+/, "")
    .replace(/\n*<\/(content|entries)>\s*$/, "")
    .trimEnd()
}

/** Every argument a call was given, as one text to look for a path in. */
const argumentText = (args: Record<string, unknown>) =>
  Object.values(args)
    .map((value) =>
      typeof value === "string" ? value : JSON.stringify(value ?? "")
    )
    .join("\n")

export function trialSteps(
  detail: Pick<TrialDetail, "run" | "trace" | "diff" | "grade">
): { steps: TrialStep[]; turns: Turn[] } {
  const { run, trace, grade } = detail
  const diffs = fileDiffs(detail.diff)
  const paired = pairSteps(trace)
  const workspace =
    run.workspace?.path ??
    workspaceFromChanges(
      paired
        .filter(({ call }) => CHANGING_TOOLS.has(call.name.toLowerCase()))
        .flatMap(({ call }) => changedPaths(call.args)),
      diffs
    )

  const steps: TrialStep[] = []
  const args: Record<string, unknown>[] = []
  const turns: Turn[] = []
  let call = 0
  const start = trace.reduce((earliest, event) => {
    const time = event.type === "usage" ? NaN : Date.parse(event.at ?? "")
    return time < earliest ? time : earliest
  }, Infinity)

  function turnFor(turn: number): Turn {
    const last = turns.at(-1)
    if (last?.turn === turn) return last
    turns.push({ turn, said: [], steps: [] })
    return turns.at(-1)!
  }

  for (const event of trace) {
    if (event.type === "message" && event.role === "assistant") {
      const text = textOf(event.content).trim()
      if (text) turnFor(event.turn).said.push(text)
    }
    if (event.type !== "tool_call") continue
    const { call: made, result, failed } = paired[call++]
    // Codex's `exec` is a wrapper around the calls printed beside it; traces written by
    // older versions of sift record it, with neither arguments nor a result.
    const isWrapper =
      made.name === "exec" && !result && Object.keys(made.args).length === 0
    if (isWrapper) continue

    const changes = CHANGING_TOOLS.has(made.name.toLowerCase())
    const files = changes
      ? diffs.filter((file) =>
          changedPaths(made.args).some(
            (path) =>
              forwardSlashes(withinWorkspace(path, workspace)) === file.path
          )
        )
      : []
    const output = result ? unwrapped(textOf(result.output)) : ""
    const at = event.at ?? result?.at ?? null
    const step: TrialStep = {
      n: steps.length + 1,
      turn: event.turn,
      tool: made.name,
      target: withinWorkspace(targetOf(made.args), workspace),
      status: result ? (failed ? "failed" : "ok") : null,
      exitCode: result?.exit_code ?? null,
      ms: result?.ms ?? null,
      at,
      sinceStartMs: at === null ? null : Date.parse(at) - start,
      // A change that worked only says so, which its status and its diff show.
      output: files.length > 0 && !failed ? "" : output,
      files,
      flaggedBy: null,
    }
    steps.push(step)
    args.push(made.args)
    turnFor(event.turn).steps.push(step)
  }

  for (const check of grade?.checks ?? []) {
    if (check.verdict !== "fail") continue
    for (const flagged of overlayCalls(check.details) ?? []) {
      const sameCall = steps.filter(
        (step) => step.turn === flagged.turn && step.tool === flagged.tool
      )
      const naming = sameCall.filter((step) =>
        flagged.paths.some((path) =>
          argumentText(args[step.n - 1]).includes(path)
        )
      )
      // The check resolves a relative path, which the arguments then do not hold.
      const found =
        naming.length > 0 ? naming : sameCall.length === 1 ? sameCall : []
      found.forEach((step) => (step.flaggedBy = check.name))
    }
  }
  return { steps, turns }
}

/**
 * As `formatDuration`, with one decimal from 1s to under 10s, where most steps fall and whole
 * seconds would make them read alike.
 */
export function formatStepDuration(ms: number): string {
  // From 9,950 one decimal would round to "10.0s".
  return ms >= 1000 && ms < 9950
    ? `${(ms / 1000).toFixed(1)}s`
    : formatDuration(ms)
}

/** The step that made each file what the diff shows: the last one to change it. */
export function lastChanges(steps: TrialStep[]): Map<string, number> {
  return new Map(
    steps.flatMap((step) => step.files.map((file) => [file.path, step.n]))
  )
}
