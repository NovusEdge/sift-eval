import type { TrialListItem } from "@/lib/api"
import { groupBy } from "@/lib/data/groupBy"
import { isGraded, suitePassRate } from "@/lib/data/passRate"
import { finishedPoints } from "@/lib/data/runProgress"
import { passRateSeries } from "@/lib/data/series"

import { startLabels } from "./points"

/** What the pass rate card's lines run along. `text` is the switch's choice, `axis` its x title. */
export const PASS_RATE_FORMS = [
  { id: "trials", text: "as trials come in", axis: "trials so far" },
  { id: "tasks", text: "as tasks get harder", axis: "easiest task first" },
  { id: "batch", text: "by batch", axis: "batch" },
] as const

export type PassRateForm = (typeof PASS_RATE_FORMS)[number]["id"]

export type FormLine = {
  config: string
  /** One for each place on the x axis, null where the config has no point. */
  values: (number | null)[]
}

export type FormData = {
  xLabels: string[]
  /** Those of `configs` with at least one point, in the order asked for. */
  lines: FormLine[]
}

/** In start order; the id settles trials that started in the same second. */
function gradedInOrder(trials: readonly TrialListItem[], config: string) {
  return trials
    .filter((trial) => trial.config_slug === config && isGraded(trial))
    .sort(
      (a, b) =>
        a.started_at.localeCompare(b.started_at) ||
        a.trial_id.localeCompare(b.trial_id)
    )
}

const withPoints = (lines: FormLine[]) =>
  lines.filter(({ values }) => values.some((value) => value !== null))

/** Point n is the pass rate over the config's first n graded trials. */
export function trialsForm(
  trials: readonly TrialListItem[],
  configs: readonly string[]
): FormData {
  const own = configs.map((config) => ({
    config,
    graded: gradedInOrder(trials, config),
  }))
  const longest = Math.max(0, ...own.map(({ graded }) => graded.length))
  const places = Array.from({ length: longest }, (_, index) => index + 1)
  return {
    xLabels: places.map(String),
    lines: withPoints(
      own.map(({ config, graded }) => ({
        config,
        values: places.map((n) =>
          n <= graded.length ? suitePassRate(graded.slice(0, n)) : null
        ),
      }))
    ),
  }
}

/** Every task with a graded trial, the highest share of trials passed first, ties by name. */
export function tasksByEase(trials: readonly TrialListItem[]): string[] {
  return [...groupBy(trials.filter(isGraded), (trial) => trial.task)]
    .map(([task, own]) => ({
      task,
      share:
        own.filter(({ verdict }) => verdict === "pass").length / own.length,
    }))
    .sort((a, b) => b.share - a.share || a.task.localeCompare(b.task))
    .map(({ task }) => task)
}

/**
 * Point k is the mean of the config's per-task pass rates over the first k tasks, of those it
 * ran. A task it did not run leaves the point where it was.
 */
export function tasksForm(
  trials: readonly TrialListItem[],
  configs: readonly string[]
): FormData {
  const tasks = tasksByEase(trials)
  return {
    xLabels: tasks,
    lines: withPoints(
      configs.map((config) => {
        const graded = gradedInOrder(trials, config)
        const soFar = new Set<string>()
        return {
          config,
          values: tasks.map((task) => {
            soFar.add(task)
            return suitePassRate(graded.filter((t) => soFar.has(t.task)))
          }),
        }
      })
    ),
  }
}

export function batchForm(
  trials: readonly TrialListItem[],
  configs: readonly string[],
  running: ReadonlySet<string> = new Set()
): FormData & { batchIds: string[] } {
  // Untracked trials come from any number of runs, so they have no one place in time. A
  // batch of other configs only would be an empty place on the axis.
  const points = finishedPoints(
    passRateSeries(
      trials.filter(
        (t) => t.batch_id !== null && configs.includes(t.config_slug)
      )
    ),
    running
  )
  return {
    batchIds: points.map(({ batchId }) => batchId),
    xLabels: startLabels(points),
    lines: withPoints(
      configs.map((config) => ({
        config,
        values: points.map((point) => point.configs[config]?.rate ?? null),
      }))
    ),
  }
}

/** The z of a 95% interval. */
const Z = 1.96

/** The Wilson score interval for `passed` of `graded`. */
export function wilsonInterval(passed: number, graded: number) {
  const share = passed / graded
  const spread = (Z * Z) / graded
  const middle = (share + spread / 2) / (1 + spread)
  const reach =
    (Z / (1 + spread)) *
    Math.sqrt((share * (1 - share)) / graded + spread / (4 * graded))
  return {
    low: Math.max(0, middle - reach),
    high: Math.min(1, middle + reach),
  }
}

/** The interval after each of the config's graded trials, in the order of `trialsForm`. */
export function intervalByTrial(
  trials: readonly TrialListItem[],
  config: string
) {
  let passed = 0
  return gradedInOrder(trials, config).map((trial, index) => {
    if (trial.verdict === "pass") passed += 1
    return wilsonInterval(passed, index + 1)
  })
}
