import type { CheckTally, Summary, TrialListItem } from "../api"
import { failedTrialCount } from "./checkCounts"
import { runOrder } from "./grid"
import { groupBy } from "./groupBy"
import { matchesConfig } from "./matchesConfig"
import { isGraded } from "./passRate"
import { isTooFewGraded } from "./trust"

/** One task under one config. */
export type Cell = { task: string; config: string }

/** In the order that settles a tie between findings with as many trials not passed. */
const KINDS = ["no-verdict", "task", "check", "cell"] as const

export type Finding = {
  /** Stays the same across refetches, so that an address can name it. */
  id: string
  kind: (typeof KINDS)[number]
  statement: string
  detail: string
  cells: Cell[]
  /** Every trial of the cells, by config and then in run order. */
  trials: TrialListItem[]
  notPassed: TrialListItem[]
  /** The check behind it, or why its trials never ran; `check` is null for the latter. */
  tag: { check: string | null; text: string } | null
}

type Filtered = { config?: string; task?: string }

/** A finding before the parts that follow from its cells. */
type Claim = Pick<Finding, "id" | "kind" | "statement" | "detail" | "cells"> & {
  /** Left out, the tag is read from the cells. */
  tag?: Finding["tag"]
}

/** Two trials that agree are chance as often as not. */
const FEWEST_WITHOUT_VERDICT = 2
const FEWEST_CHECK_FAILS = 2

/**
 * What the trials the filters let through say, the most trials not passed first. `summary`
 * holds every config and task, and `filtered` picks from it as `checkCounts` does.
 */
export function findFindings(
  trials: readonly TrialListItem[],
  summary: Pick<Summary, "configs">,
  filtered: Filtered = {}
): Finding[] {
  const silent = noVerdictClaims(trials)
  const tasks = taskClaims(trials)
  const claims = [
    ...silent,
    ...tasks,
    ...cellClaims(trials, tasks),
    ...checkClaims(trials, summary, filtered),
  ]
  return claims
    .map((claim) => finding(claim, trials, summary))
    .sort(
      (a, b) =>
        b.notPassed.length - a.notPassed.length ||
        KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind) ||
        a.id.localeCompare(b.id)
    )
}

/** The line under the list, for what no finding covers, or null when there is nothing to add. */
export function findingsNote(
  trials: readonly TrialListItem[],
  findings: readonly Finding[]
): string | null {
  const failed = trials.filter((trial) => trial.verdict === "fail").length
  if (findings.length === 0) {
    if (failed === 1) {
      return "No pattern: 1 trial failed."
    }
    if (failed > 1) {
      return `No pattern: the ${failed} failed trials are spread over tasks and configs.`
    }
    const unsettled = trials.filter((trial) => trial.verdict !== "pass").length
    return unsettled === 0
      ? "Nothing failed under these filters."
      : `Nothing failed. ${counted(unsettled, "trial")} did not pass or fail.`
  }

  // A config's finding, and a check that fails under one config, name no task.
  const named = new Set(
    findings.flatMap(({ id, cells }) => {
      const isOfTasks = id.startsWith("task:") || id.startsWith("cells:")
      const tasks = new Set(cells.map((cell) => cell.task))
      return isOfTasks || (id.startsWith("check:") && tasks.size === 1)
        ? [...tasks]
        : []
    })
  )
  const rest = trials.filter((trial) => !named.has(trial.task))
  const count = new Set(rest.map((trial) => trial.task)).size
  if (count === 0) return null
  const graded = rest.filter(isGraded)
  const others = count === 1 ? "The other task" : `The other ${count} tasks`
  return graded.length === 0
    ? `${others}: no trial graded.`
    : `${others}: ${passes(graded).length} of ${graded.length} passed.`
}

function noVerdictClaims(trials: readonly TrialListItem[]): Claim[] {
  const isSilent = (own: TrialListItem[]) =>
    own.length >= FEWEST_WITHOUT_VERDICT && !own.some(isGraded)
  const claim = (id: string, name: string, own: TrialListItem[]): Claim => ({
    id,
    kind: "no-verdict",
    statement: `${name} never got a verdict`,
    detail: [`${own.length} of ${own.length} trials`, ...neverRan(own)].join(
      ", "
    ),
    cells: cellsOf(own),
  })

  const configs = [...groupBy(trials, (trial) => trial.config_slug)].filter(
    ([, own]) => isSilent(own)
  )
  const silentConfigs = new Set(configs.map(([config]) => config))
  const others = trials.filter((trial) => !silentConfigs.has(trial.config_slug))
  const tasks = [...groupBy(others, (trial) => trial.task)].filter(([, own]) =>
    isSilent(own)
  )
  return [
    ...configs.map(([config, own]) => claim(`config:${config}`, config, own)),
    ...tasks.map(([task, own]) => claim(`task:${task}`, task, own)),
  ]
}

/** How many of the trials each kind of error stopped, when that accounts for all of them. */
function neverRan(trials: readonly TrialListItem[]): string[] {
  if (trials.some((trial) => trial.status === "ok")) return []
  return [...groupBy(trials, (trial) => trial.status)]
    .sort(([, a], [, b]) => b.length - a.length)
    .map(([status, own]) => counted(own.length, status.replace("_", " ")))
}

function taskClaims(trials: readonly TrialListItem[]): Claim[] {
  return [...groupBy(trials, (trial) => trial.task)].flatMap(([task, own]) => {
    const graded = own.filter(isGraded)
    if (isTooFewGraded(graded.length)) return []
    const byConfig = [...groupBy(graded, (trial) => trial.config_slug).values()]
    const never = byConfig.filter((cell) => passes(cell).length === 0).length
    const claim = (statement: string, detail: string): Claim[] => [
      {
        id: `task:${task}`,
        kind: "task",
        statement,
        detail,
        cells: cellsOf(own),
      },
    ]
    const passed = passes(graded).length
    if (passed === 0) {
      const under =
        byConfig.length > 1 ? `, under ${byConfig.length} configs` : ""
      return claim(
        `${task} never passes`,
        `0 of ${graded.length} passed${under}`
      )
    }
    if (byConfig.length < 2 || never * 2 < byConfig.length) return []
    const verb = never === 1 ? "passes" : "pass"
    return claim(
      `${task}: ${never} of ${byConfig.length} configs never ${verb} it`,
      `${passed} of ${graded.length} passed`
    )
  })
}

/**
 * A config that fails a task every time while passing others. There is no wording for a
 * single config: its cell is the whole task, which the task's own finding covers.
 */
function cellClaims(
  trials: readonly TrialListItem[],
  tasks: readonly Claim[]
): Claim[] {
  const covered = new Set(tasks.map((claim) => claim.id))
  const passing = passes(trials)
  return [...groupBy(trials, (trial) => trial.task)].flatMap(([task, own]) => {
    if (covered.has(`task:${task}`)) return []
    const graded = own.filter(isGraded)
    const failing = [...groupBy(graded, (trial) => trial.config_slug)]
      .filter(
        ([config, cell]) =>
          !isTooFewGraded(cell.length) &&
          passes(cell).length === 0 &&
          passing.some(
            (trial) => trial.config_slug === config && trial.task !== task
          )
      )
      .map(([config]) => config)
      .sort()
    if (failing.length === 0) return []

    const isFailing = (trial: TrialListItem) =>
      failing.includes(trial.config_slug)
    const rest = graded.filter((trial) => !isFailing(trial))
    const elsewhere =
      rest.length > 0
        ? `, ${passes(rest).length} of ${rest.length} under the other configs`
        : ""
    const who =
      failing.length === 1
        ? `${failing[0]} fails`
        : failing.length === 2
          ? `${failing[0]} and ${failing[1]} fail`
          : `${failing.length} configs fail`
    return [
      {
        id: `cells:${task}`,
        kind: "cell" as const,
        statement: `${task}: ${who} every time`,
        detail: `0 of ${graded.filter(isFailing).length} passed${elsewhere}`,
        cells: failing.map((config) => ({ task, config })),
      },
    ]
  })
}

/** A check whose failed trials are all under one config, or else all on one task. */
function checkClaims(
  trials: readonly TrialListItem[],
  summary: Pick<Summary, "configs">,
  { config, task }: Filtered
): Claim[] {
  const fails = new Map<string, (Cell & { count: number })[]>()
  for (const [slug, report] of Object.entries(summary.configs)) {
    if (!matchesConfig(slug, config)) continue
    for (const [name, check] of Object.entries(report.checks)) {
      for (const [onTask, tally] of Object.entries(check.tasks)) {
        if (task && onTask !== task) continue
        const count = failedUnder(tally)
        if (count === 0) continue
        const cells = fails.get(name) ?? []
        cells.push({ task: onTask, config: slug, count })
        fails.set(name, cells)
      }
    }
  }

  const graded = trials.filter(isGraded)
  const gradedConfigs = new Set(graded.map((trial) => trial.config_slug)).size
  const gradedTasks = new Set(graded.map((trial) => trial.task)).size

  return [...fails].flatMap(([name, cells]) => {
    const failed = cells.reduce((sum, cell) => sum + cell.count, 0)
    if (failed < FEWEST_CHECK_FAILS) return []
    const configs = [...new Set(cells.map((cell) => cell.config))].sort()
    const tasks = [...new Set(cells.map((cell) => cell.task))].sort()
    const claim = (only: string, detail: string): Claim[] => [
      {
        id: `check:${name}`,
        kind: "check",
        statement: `${name} fails only ${only}`,
        detail,
        cells: cells.map(({ task, config }) => ({ task, config })),
        tag: { check: name, text: `failed ${failed}` },
      },
    ]
    if (configs.length === 1 && gradedConfigs >= 2) {
      const all = failedTrialCount(summary, { config: configs[0], task })
      return claim(
        `under ${configs[0]}`,
        `${failed} of ${configs[0]}'s ${counted(all, "failed trial")}, on ${listed(tasks, "tasks")}`
      )
    }
    if (tasks.length === 1 && gradedTasks >= 2) {
      const all = failedTrialCount(summary, { config, task: tasks[0] })
      return claim(
        `on ${tasks[0]}`,
        `${failed} of ${tasks[0]}'s ${counted(all, "failed trial")}, under ${listed(configs, "configs")}`
      )
    }
    return []
  })
}

function finding(
  { tag, ...claim }: Claim,
  trials: readonly TrialListItem[],
  summary: Pick<Summary, "configs">
): Finding {
  const keys = new Set(claim.cells.map(cellKey))
  const own = trials
    .filter((trial) => keys.has(cellKey(cellOf(trial))))
    .sort(
      (a, b) =>
        a.config_slug.localeCompare(b.config_slug) ||
        (runOrder(a) < runOrder(b) ? -1 : 1)
    )
  return {
    ...claim,
    trials: own,
    notPassed: own.filter((trial) => trial.verdict !== "pass"),
    tag: tag !== undefined ? tag : tagOf(claim, own, summary),
  }
}

/** The check that failed, or could not grade, the most trials of the finding's cells. */
function tagOf(
  { kind, cells }: Pick<Claim, "kind" | "cells">,
  trials: readonly TrialListItem[],
  summary: Pick<Summary, "configs">
): Finding["tag"] {
  const isUngraded = kind === "no-verdict"
  if (isUngraded) {
    const [reason] = neverRan(trials)
    // "9 infra errors" reads as a count of trials; the tag puts the reason first.
    if (reason) {
      const [count, ...words] = reason.split(" ")
      return {
        check: null,
        text: `${words.join(" ").replace(/s$/, "")} ${count}`,
      }
    }
  }
  const counts = new Map<string, number>()
  for (const { task, config } of cells) {
    const checks = summary.configs[config]?.checks ?? {}
    for (const [name, check] of Object.entries(checks)) {
      const tally = check.tasks[task]
      if (!tally) continue
      const count = isUngraded ? tally.error : failedUnder(tally)
      if (count > 0) counts.set(name, (counts.get(name) ?? 0) + count)
    }
  }
  const [most] = [...counts].sort(
    ([a, x], [b, y]) => y - x || a.localeCompare(b)
  )
  if (!most) return null
  const [check, count] = most
  return {
    check,
    text: `${isUngraded ? "could not grade" : "failed"} ${count}`,
  }
}

const failedUnder = (tally: CheckTally) => tally.failed_trials ?? tally.fail

const passes = (trials: readonly TrialListItem[]) =>
  trials.filter((trial) => trial.verdict === "pass")

const cellOf = ({ task, config_slug }: TrialListItem): Cell => ({
  task,
  config: config_slug,
})

const cellKey = ({ task, config }: Cell) => JSON.stringify([task, config])

const cellsOf = (trials: readonly TrialListItem[]): Cell[] =>
  [...groupBy(trials, (trial) => cellKey(cellOf(trial))).values()].map(
    ([trial]) => cellOf(trial)
  )

const counted = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? "" : "s"}`

/** Up to three names in full, and a count beyond that. */
const listed = (names: string[], noun: string) =>
  names.length > 3 ? `${names.length} ${noun}` : names.join(", ")
