import type {
  Decision,
  DecisionList,
  ListedDecision,
  UndecidedReport,
  VerdictCounts,
} from "@/lib/api"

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
}

/** The report's lines merged across tasks. `trialCount` is every trial the filters select. */
export function undecidedLines(report: UndecidedReport) {
  const byBehaviour = new Map<string, UndecidedLine>()
  let trialCount = 0
  for (const [task, entry] of Object.entries(report.tasks)) {
    trialCount += entry.trials
    for (const { behaviour, trials, verdicts } of entry.undecided) {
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
    }
  }
  const all = [...byBehaviour.values()].sort(
    (a, b) => b.trials - a.trials || compare(a.behaviour, b.behaviour)
  )
  for (const line of all) {
    line.tasks.sort((a, b) => b.trials - a.trials || compare(a.task, b.task))
  }
  return {
    lines: all.filter((line) => line.kind !== "incomplete"),
    incomplete: all.filter((line) => line.kind === "incomplete"),
    trialCount,
  }
}

/**
 * Escapes what does not print, every space but the plain one, and the backslash, so that a
 * name the agent chose cannot pass for another.
 */
export function printable(text: string): string {
  return text.replace(/[\\\p{C}\p{Zl}\p{Zp}\p{Zs}]/gu, (char) => {
    if (char === " ") return char
    const quoted = JSON.stringify(char).slice(1, -1)
    if (quoted !== char) return quoted
    return char
      .split("")
      .map((unit) => `\\u${unit.charCodeAt(0).toString(16).padStart(4, "0")}`)
      .join("")
  })
}

/**
 * The decision that settles a line: one the UI could have saved, for every task. A line with
 * one is settled, a line without is open.
 */
export function decisionOnLine(
  line: { behaviour: string },
  decisions: ListedDecision[]
): ListedDecision | null {
  const found = decisions.find(
    (decision) =>
      decision.behaviour === line.behaviour &&
      decision.source === "saved" &&
      decision.match === "exact" &&
      !decision.stale &&
      !decision.tasks
  )
  return found ?? null
}

/**
 * Decisions in use out of those plus the open lines. Null under a filter, where the server
 * cannot say which decisions are in use, and when there is nothing to count.
 */
export function decisionProgress(
  report: UndecidedReport,
  lines: { behaviour: string }[],
  decisions: ListedDecision[]
): { decided: number; total: number } | null {
  if (report.unused_decisions === null) return null
  const unused = new Set(report.unused_decisions)
  const open = new Set(
    lines
      .filter((line) => !decisionOnLine(line, decisions))
      .map((line) => line.behaviour)
  )
  const inUse = new Set(
    decisions
      .filter(({ stale, behaviour }) => !stale && !unused.has(behaviour))
      .map(({ behaviour }) => behaviour)
      .filter((behaviour) => !open.has(behaviour))
  )
  const total = inUse.size + open.size
  return total === 0 ? null : { decided: inUse.size, total }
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
