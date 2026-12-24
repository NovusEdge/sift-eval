import type { TrialListItem } from "../api"
import { groupBy } from "./groupBy"

export type PassRateRange = {
  rate: number
  /** The rate if every shaky trial had failed. */
  low: number
  /** The rate if every shaky trial had passed. */
  high: number
}

/** The part of a summary that names its stale and undecided trials. */
export type ShakyTrials = {
  stale_trials: { trial_id: string }[]
  uncertain_trials: { trial_id: string }[]
}

/**
 * The record gaps that could change a trial's verdict.
 *
 * "no steps recorded" is not one. A runner that records no steps gives every trial that gap,
 * so every rate would range from 0 to 100%. A check that needs steps (a trajectory check, or a
 * judge check given the step summary) grades such a trial as an error, which is in no pass
 * rate.
 */
const VERDICT_AFFECTING_GAPS = new Set([
  "run stopped at its timeout",
  "diff truncated",
  "diff capture failed",
])

/** The stale and undecided trials. `isShaky` adds the ones with a gap that counts. */
export function shakyTrialIds(summary: ShakyTrials): Set<string> {
  return new Set(
    [...summary.stale_trials, ...summary.uncertain_trials].map(
      (trial) => trial.trial_id
    )
  )
}

/** Whether a trial's verdict could change: it is stale, undecided, or has a gap that counts. */
export function isShaky(
  trial: TrialListItem,
  shakyIds: ReadonlySet<string>
): boolean {
  return shakyIds.has(trial.trial_id) || countedGaps(trial).length > 0
}

/**
 * The gaps in a trial's record that make a number shaky. An errored or ungraded trial has
 * none, because it is in no pass rate.
 */
export function countedGaps(trial: TrialListItem): string[] {
  if (!isGraded(trial)) return []
  return trial.record_gaps.filter((gap) => VERDICT_AFFECTING_GAPS.has(gap))
}

/** Whether a trial counts towards a pass rate; errored and ungraded ones do not. */
export function isGraded({ verdict }: TrialListItem): boolean {
  return verdict === "pass" || verdict === "fail" || verdict === "uncertain"
}

/**
 * The mean over tasks of each task's pass rate, or null when nothing was graded.
 *
 * This is `suite_pass_rate` in sift's report. Dividing passes by trials instead would let
 * a task with more repeats weigh more.
 */
export function suitePassRate(trials: readonly TrialListItem[]): number | null {
  const byTask = groupBy(trials.filter(isGraded), (trial) => trial.task)
  if (byTask.size === 0) return null
  let sumOfRates = 0
  for (const repeats of byTask.values()) {
    const passed = repeats.filter((trial) => trial.verdict === "pass").length
    sumOfRates += passed / repeats.length
  }
  // A sum of fractions: 1/5 and 2/5 average 0.30000000000000004 where 3/5 and 0 average 0.3.
  // Rounded so that rates equal on paper tie when configs are ranked.
  return Math.round((sumOfRates / byTask.size) * 1e9) / 1e9
}

/**
 * The pass rate and how far shaky trials could move it, or null when nothing was graded.
 * `shakyIds` comes from `shakyTrialIds`; trials with a gap that counts are found here.
 */
export function passRateRange(
  trials: readonly TrialListItem[],
  shakyIds: ReadonlySet<string>
): PassRateRange | null {
  const rate = suitePassRate(trials)
  if (rate === null) return null
  const rateIfShaky = (verdict: "pass" | "fail") =>
    suitePassRate(
      trials.map((trial) =>
        isShaky(trial, shakyIds) ? { ...trial, verdict } : trial
      )
    ) ?? rate
  return { rate, low: rateIfShaky("fail"), high: rateIfShaky("pass") }
}
