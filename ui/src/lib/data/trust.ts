import type { TrialListItem } from "../api"
import { groupBy } from "./groupBy"
import {
  countedGaps,
  isGraded,
  isShaky,
  type PassRateRange,
  passRateRange,
  type ShakyTrials,
  shakyTrialIds,
} from "./passRate"

export type TrustMark = "rate" | "change" | "few-trials"

export type TrustReason = {
  /**
   * "stale", "undecided", "few-trials", or a phrase from `record_gaps` as the server words
   * it, such as "diff truncated". Show a phrase as it is.
   */
  reason: string
  count: number
}

/** What the `TrustMark` component beside a number shows, counted over the trials behind it. */
export type TrustWarning = {
  reasons: TrustReason[]
  /** Left out when no trial is shaky and the number only has too few. */
  shakyTrials?: number
}

const MIN_TRIALS = 3

// Rates are sums of fractions, so 0.75 - 0.7 comes out just above a 0.05 threshold.
const ROUNDING = 1e-9

/** Whether a number built on these trials has too few graded ones to rely on. */
export function hasTooFewTrials(trials: readonly TrialListItem[]): boolean {
  return isTooFewGraded(trials.filter(isGraded).length)
}

/** `hasTooFewTrials` for a chart, which holds the count and not the trials. */
export function isTooFewGraded(gradedTrials: number): boolean {
  return gradedTrials < MIN_TRIALS
}

/** Whether the shaky trials could put the rate on the other side of `value`. */
function crosses(range: PassRateRange, value: number): boolean {
  return range.low < value - ROUNDING && range.high > value + ROUNDING
}

/** Where a number needs a warning mark, or null when shaky trials cannot change what it says. */
export function trustMark({
  range,
  trials,
  threshold,
  comparedWith,
}: {
  range: PassRateRange
  /** The trials the number is built on. */
  trials: readonly TrialListItem[]
  /** A share, like the rates: 5 points is 0.05. */
  threshold: number
  /** The pass rate the change arrow is measured from, or null when there is none. */
  comparedWith: number | null
}): TrustMark | null {
  if (hasTooFewTrials(trials)) return "few-trials"
  if (comparedWith !== null && crosses(range, comparedWith)) return "change"
  if (range.high - range.low > threshold + ROUNDING) return "rate"
  return null
}

/**
 * Why a number built on these trials is shaky. A trial with several reasons counts under
 * each, so the counts can add up to more than the shaky trials.
 */
export function trustReasons(
  trials: readonly TrialListItem[],
  summary: ShakyTrials
): TrustReason[] {
  const ids = new Set(trials.map((trial) => trial.trial_id))
  const countHere = (listed: { trial_id: string }[]) =>
    listed.filter(({ trial_id }) => ids.has(trial_id)).length

  const stale = countHere(summary.stale_trials)
  const undecided = countHere(summary.uncertain_trials)

  const reasons: TrustReason[] = []
  if (stale > 0) reasons.push({ reason: "stale", count: stale })
  if (undecided > 0) reasons.push({ reason: "undecided", count: undecided })
  for (const [gap, own] of groupBy(trials.flatMap(countedGaps), (gap) => gap)) {
    reasons.push({ reason: gap, count: own.length })
  }
  if (hasTooFewTrials(trials)) {
    const graded = trials.filter(isGraded).length
    reasons.push({ reason: "few-trials", count: graded })
  }
  return reasons
}

/** The warning over these trials, whether or not the number needs one. */
export function warningOver(
  trials: readonly TrialListItem[],
  summary: ShakyTrials
): TrustWarning {
  const shakyIds = shakyTrialIds(summary)
  const shaky = trials.filter((trial) => isShaky(trial, shakyIds))
  return {
    reasons: trustReasons(trials, summary),
    shakyTrials: shaky.length || undefined,
  }
}

/**
 * The warning for the pass rate of these trials, or null when it needs none. Where an arrow
 * stands beside the rate, pass its previous rate as `comparedWith`: a range that crosses it
 * is about the change, and `changeWarning` returns that one.
 */
export function rateWarning(
  trials: readonly TrialListItem[],
  summary: ShakyTrials,
  {
    threshold,
    comparedWith,
  }: { threshold: number; comparedWith: number | null }
): TrustWarning | null {
  const range = passRateRange(trials, shakyTrialIds(summary))
  const mark = range && trustMark({ range, trials, threshold, comparedWith })
  if (mark === null || mark === "change") return null
  return warningOver(trials, summary)
}

/**
 * How the tasks behind the two rates of a change differ, or null when every config ran the
 * same ones or one side graded nothing. `reason` reads after `count`: the tasks before, or
 * the configs that differ when the tasks of all configs together do not. Only graded trials
 * count, because no other is in either rate.
 */
export function taskSetChange(
  trials: readonly TrialListItem[],
  previousTrials: readonly TrialListItem[]
): TrustReason | null {
  const gradedTasks = (own: readonly TrialListItem[]) =>
    new Set(own.filter(isGraded).map((trial) => trial.task))
  const now = gradedTasks(trials)
  const before = gradedTasks(previousTrials)
  if (now.size === 0 || before.size === 0) return null
  const shared = [...now].filter((task) => before.has(task)).length
  if (shared === now.size && shared === before.size) {
    // Over several configs, one can cover the tasks another no longer runs.
    const byConfig = (own: readonly TrialListItem[]) =>
      groupBy(own.filter(isGraded), (trial) => trial.config_slug)
    const nowByConfig = byConfig(trials)
    const beforeByConfig = byConfig(previousTrials)
    const configs = [
      ...new Set([...nowByConfig.keys(), ...beforeByConfig.keys()]),
    ]
    const oneSided = configs.filter(
      (config) => !nowByConfig.has(config) || !beforeByConfig.has(config)
    )
    if (oneSided.length > 0) {
      return {
        reason: `of ${configs.length} configs ran in only one of the two batches`,
        count: oneSided.length,
      }
    }
    const changed = configs.filter((config) => {
      const ran = gradedTasks(nowByConfig.get(config)!)
      const ranBefore = gradedTasks(beforeByConfig.get(config)!)
      return (
        ran.size !== ranBefore.size ||
        [...ran].some((task) => !ranBefore.has(task))
      )
    })
    if (changed.length === 0) return null
    return {
      reason: `of ${configs.length} configs ran different tasks before`,
      count: changed.length,
    }
  }

  const tasks = (count: number) => (count === 1 ? "task" : "tasks")
  let since = `${now.size} now, ${shared} shared`
  if (shared === 0) since = `${now.size} other ${tasks(now.size)} now`
  else if (shared === now.size) since = `${now.size} of them now`
  return {
    reason: `${tasks(before.size)} before, ${since}`,
    count: before.size,
  }
}

/**
 * The warning for the change from a previous batch to these trials, or null when it needs
 * none. It needs one when shaky trials could reverse it, when either batch has too few, or
 * when the two ran different tasks.
 */
export function changeWarning(
  trials: readonly TrialListItem[],
  previous: { rate: number; trials: readonly TrialListItem[] },
  summary: ShakyTrials
): TrustWarning | null {
  const range = passRateRange(trials, shakyTrialIds(summary))
  if (!range) return null
  const isPreviousTooSmall = hasTooFewTrials(previous.trials)
  const hasShakyFigure =
    isPreviousTooSmall ||
    hasTooFewTrials(trials) ||
    crosses(range, previous.rate)
  const tasks = taskSetChange(trials, previous.trials)
  // Without a doubt from the trials, their shaky ones cannot change the arrow and are not
  // listed beside the tasks.
  if (!hasShakyFigure) return tasks && { reasons: [tasks] }
  const warning = warningOver(trials, summary)
  const reasons = [...warning.reasons]
  if (isPreviousTooSmall) {
    reasons.push({
      reason: "graded in the batch before, too few to rely on",
      count: previous.trials.filter(isGraded).length,
    })
  }
  if (tasks) reasons.push(tasks)
  return { ...warning, reasons }
}
