import type {
  CoveringDecision,
  Decision,
  DecisionCoverage,
  DecisionList,
  ListedDecision,
  UndecidedReport,
  UndecidedRow,
  UndecidedTask,
  VerdictCounts,
} from "@/lib/api"

import { matchesPattern } from "./behaviourPattern"

const PREFIXES = {
  tool: "tool:",
  file: "file:",
  incomplete: "incomplete record: ",
} as const

export type LineKind = keyof typeof PREFIXES

export type LineTask = {
  task: string
  /** The task's trials that show the behaviour. */
  trials: number
  verdicts: VerdictCounts
  /** All of the task's trials. */
  taskTrials: number
  taskVerdicts: VerdictCounts
}

export type UndecidedLine = {
  behaviour: string
  kind: LineKind
  /** The behaviour without its prefix, safe to show. */
  name: string
  trials: number
  verdicts: VerdictCounts
  /** The task with the most trials that show the behaviour comes first. */
  tasks: LineTask[]
  /** What covers the behaviour in those tasks; empty on an open line. */
  decisions: CoveringDecision[]
}

/**
 * The report's lines merged across tasks. A behaviour that decisions cover in only some
 * tasks is in both `lines` and `decided`, each with the trials of its own tasks.
 * `trialCount` is every trial the filters select.
 */
export function undecidedLines(report: UndecidedReport) {
  const open = mergedLines(report, (entry) => entry.undecided)
  const trialCounts = Object.values(report.tasks).map(({ trials }) => trials)
  return {
    lines: open.filter((line) => line.kind !== "incomplete"),
    incomplete: open.filter((line) => line.kind === "incomplete"),
    decided: mergedLines(report, (entry) => entry.decided),
    trialCount: trialCounts.reduce((sum, trials) => sum + trials, 0),
  }
}

function mergedLines(
  report: UndecidedReport,
  rowsOf: (
    entry: UndecidedTask
  ) => (UndecidedRow & { decisions?: CoveringDecision[] })[]
): UndecidedLine[] {
  const byBehaviour = new Map<string, UndecidedLine>()
  for (const [task, entry] of Object.entries(report.tasks)) {
    for (const row of rowsOf(entry)) {
      const { behaviour, trials, verdicts, decisions = [] } = row
      const line = byBehaviour.get(behaviour) ?? emptyLine(behaviour)
      byBehaviour.set(behaviour, line)
      line.trials += trials
      line.verdicts = addCounts(line.verdicts, verdicts)
      line.tasks.push({
        task,
        trials,
        verdicts,
        taskTrials: entry.trials,
        taskVerdicts: entry.verdicts,
      })
      for (const decision of decisions) {
        const key = JSON.stringify(decision)
        if (line.decisions.some((held) => JSON.stringify(held) === key)) {
          continue
        }
        line.decisions.push(decision)
      }
    }
  }
  const all = [...byBehaviour.values()].sort(byMostShown)
  for (const line of all) {
    line.tasks.sort((a, b) => b.trials - a.trials || compare(a.task, b.task))
  }
  return all
}

function byMostShown(a: UndecidedLine, b: UndecidedLine): number {
  return b.trials - a.trials || compare(a.behaviour, b.behaviour)
}

/**
 * The open lines, and the decided ones settled during this visit, which keep their place.
 * `settledHere` holds the trials each showed when it was settled: a line decided in some
 * tasks before that shows more trials once decided in all, and sorting by those would move it.
 * One that was just undone still counts as decided until the next report, so it is judged
 * by the decisions the report gives it and does not leave the list in between.
 */
export function linesOnScreen(
  lines: UndecidedLine[],
  decided: UndecidedLine[],
  settledHere: ReadonlyMap<string, number>
): UndecidedLine[] {
  const open = new Set(lines.map((line) => line.behaviour))
  const held = decided.filter(
    (line) =>
      settledHere.has(line.behaviour) &&
      !open.has(line.behaviour) &&
      decisionOnLine(line, line.decisions)
  )
  const place = (line: UndecidedLine) => ({
    ...line,
    trials: settledHere.get(line.behaviour) ?? line.trials,
  })
  return [...lines, ...held].sort((a, b) => byMostShown(place(a), place(b)))
}

/**
 * The decided lines to list apart from `onScreen`: those it leaves out, and the decided part
 * of one still open in other tasks.
 */
export function linesUnderDecided(
  lines: UndecidedLine[],
  onScreen: UndecidedLine[],
  decided: UndecidedLine[]
): UndecidedLine[] {
  const open = new Set(lines.map((line) => line.behaviour))
  const shown = new Set(onScreen.map((line) => line.behaviour))
  return decided.filter(
    (line) => open.has(line.behaviour) || !shown.has(line.behaviour)
  )
}

/**
 * Escapes what does not print or draws nothing (U+2800 is a blank that Unicode counts as a
 * symbol), every space but the plain one, and the backslash, so that a name the agent chose
 * cannot pass for another.
 */
export const printable = (text: string) => escaped(text, "")

function escaped(text: string, kept: string): string {
  return text.replace(
    /[\\\p{C}\p{Zl}\p{Zp}\p{Zs}\p{Default_Ignorable_Code_Point}\u2800]/gu,
    (char) => {
      if (char === " " || kept.includes(char)) return char
      const quoted = JSON.stringify(char).slice(1, -1)
      if (quoted !== char) return quoted
      return char
        .split("")
        .map((unit) => `\\u${unit.charCodeAt(0).toString(16).padStart(4, "0")}`)
        .join("")
    }
  )
}

/**
 * Text a person allows to run: lines, tabs and backslashes stay, and what does not show is
 * escaped, so that it reads as the shell takes it.
 */
export const printableCode = (text: string) => escaped(text, "\n\t\\")

/**
 * The decision that settles a line: one the UI could have saved, for every task, the line's
 * own before a pattern's. A line with one is settled, a line without is open.
 */
export function decisionOnLine<
  D extends CoveringDecision & { stale?: boolean },
>(line: { behaviour: string }, decisions: D[]): D | null {
  const usable = decisions.filter(
    (decision) => isUndoable(decision) && !decision.stale && !decision.tasks
  )
  const found =
    usable.find(
      ({ match, behaviour }) =>
        match === "exact" && behaviour === line.behaviour
    ) ??
    usable.find(
      ({ match, behaviour }) =>
        match === "pattern" && matchesPattern(behaviour, line.behaviour)
    )
  return found ?? null
}

/** The decision on each line, or null on an open one. */
export function decisionsByLine<
  D extends CoveringDecision & { stale?: boolean },
>(lines: { behaviour: string }[], decisions: D[]): Map<string, D | null> {
  return new Map(
    lines.map((line) => [line.behaviour, decisionOnLine(line, decisions)])
  )
}

/**
 * The ticks on lines that are listed and still to decide, so that a line settled or gone
 * does not come back ticked. The same set when none is dropped.
 */
export function openTicks(
  ticked: ReadonlySet<string>,
  onLine: ReadonlyMap<string, unknown>
): ReadonlySet<string> {
  const open = [...ticked].filter((behaviour) => onLine.get(behaviour) === null)
  return open.length === ticked.size ? ticked : new Set(open)
}

/** A decision the UI can take back: one in the file sift writes. */
export function isUndoable({ source }: CoveringDecision): boolean {
  return source === "saved"
}

/**
 * What a coverage answer comes to in the table's terms. It has a row for each task and
 * behaviour, so `trials` counts trials only for one behaviour: over several, a trial counts
 * once for each.
 */
export function coveredLines(covered: DecisionCoverage["covered"]): {
  behaviours: ReadonlySet<string>
  trials: number
} {
  return {
    behaviours: new Set(covered.map(({ behaviour }) => behaviour)),
    trials: covered.reduce((sum, { trials }) => sum + trials, 0),
  }
}

/** The lines from `from` to `to` in the order shown; only `to` when `from` is not among them. */
export function rangeBetween(
  shown: string[],
  from: string | null,
  to: string
): string[] {
  const start = from === null ? -1 : shown.indexOf(from)
  const end = shown.indexOf(to)
  if (start === -1 || end === -1) return [to]
  return shown.slice(Math.min(start, end), Math.max(start, end) + 1)
}

/** The decisions that cover none of the `decided` lines. */
export function decisionsCoveringNothing(
  decisions: ListedDecision[],
  decided: UndecidedLine[]
): ListedDecision[] {
  const covering = decided.flatMap((line) => line.decisions)
  return decisions.filter(
    (decision) =>
      decision.stale ||
      !covering.some(
        (each) => each.source === decision.source && isSamePlace(each, decision)
      )
  )
}

/**
 * Decided lines out of all lines; null when there are none. A line still open in any task
 * counts as open.
 */
export function decisionProgress(
  lines: { behaviour: string }[],
  decided: { behaviour: string }[]
): { decided: number; total: number } | null {
  const open = new Set(lines.map((line) => line.behaviour))
  const settled = decided.filter((line) => !open.has(line.behaviour)).length
  const total = open.size + settled
  return total === 0 ? null : { decided: settled, total }
}

/** The list after sift saved `saved`, which replaces a saved decision in the same place. */
export function withDecision(
  list: DecisionList,
  saved: Decision
): DecisionList {
  const added: ListedDecision = { ...saved, source: "saved", stale: false }
  const decisions = [...withoutDecision(list, saved).decisions, added]
  decisions.sort((a, b) => compare(a.behaviour, b.behaviour))
  return { ...list, decisions }
}

/** The list after sift removed `removed`. It never touches the hand-edited file's decisions. */
export function withoutDecision(
  list: DecisionList,
  removed: Decision
): DecisionList {
  const decisions = list.decisions.filter(
    (decision) => decision.source !== "saved" || !isSamePlace(decision, removed)
  )
  return { ...list, decisions }
}

/** sift keeps one saved decision for a behaviour, match and set of tasks. */
export function isSamePlace(a: Decision, b: Decision): boolean {
  return (
    a.behaviour === b.behaviour &&
    a.match === b.match &&
    taskSet(a) === taskSet(b)
  )
}

function taskSet({ tasks = [] }: Decision): string {
  return JSON.stringify([...new Set(tasks)].sort())
}

function emptyLine(behaviour: string): UndecidedLine {
  const kinds = Object.keys(PREFIXES) as LineKind[]
  // sift makes no other prefix; a file is the closest thing to show one as.
  const kind =
    kinds.find((each) => behaviour.startsWith(PREFIXES[each])) ?? "file"
  return {
    behaviour,
    kind,
    name: printable(behaviour.slice(PREFIXES[kind].length)),
    trials: 0,
    verdicts: { pass: 0, fail: 0, uncertain: 0, error: 0, ungraded: 0 },
    tasks: [],
    decisions: [],
  }
}

function addCounts(a: VerdictCounts, b: VerdictCounts): VerdictCounts {
  const sum = { ...a }
  for (const [verdict, count] of Object.entries(b)) {
    sum[verdict] = (sum[verdict] ?? 0) + count
  }
  return sum
}

function compare(a: string, b: string): number {
  if (a === b) return 0
  return a < b ? -1 : 1
}
