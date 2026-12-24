import type { TrialListItem } from "../api"
import { groupBy } from "./groupBy"

export type PassRateRange = {
  rate: number
  /** The rate if every shaky trial had failed. */
  low: number
  /** The rate if every shaky trial had passed. */
  high: number
}

/** The part of a summary that names its shaky trials. */
export type ShakyTrials = {
  stale_trials: { trial_id: string }[]
  uncertain_trials: { trial_id: string }[]
}

export function shakyTrialIds(summary: ShakyTrials): Set<string> {
  return new Set(
    [...summary.stale_trials, ...summary.uncertain_trials].map(
      (trial) => trial.trial_id
    )
  )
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
  return sumOfRates / byTask.size
}

export function passRateRange(
  trials: readonly TrialListItem[],
  shakyIds: ReadonlySet<string>
): PassRateRange | null {
  const rate = suitePassRate(trials)
  if (rate === null) return null
  const rateIfShaky = (verdict: "pass" | "fail") =>
    suitePassRate(
      trials.map((trial) =>
        shakyIds.has(trial.trial_id) ? { ...trial, verdict } : trial
      )
    ) ?? rate
  return { rate, low: rateIfShaky("fail"), high: rateIfShaky("pass") }
}
