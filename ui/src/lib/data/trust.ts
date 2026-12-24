import type { TrialListItem } from "../api"
import { isGraded, type PassRateRange, type ShakyTrials } from "./passRate"

export type TrustMark = "rate" | "change" | "few-trials"

export type TrustReason = {
  reason: "stale" | "undecided" | "few-trials"
  count: number
}

const MIN_TRIALS = 3

// Rates are sums of fractions, so 0.75 - 0.7 comes out just above a 0.05 threshold.
const ROUNDING = 1e-9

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
  if (trials.filter(isGraded).length < MIN_TRIALS) return "few-trials"
  const crosses =
    comparedWith !== null &&
    range.low < comparedWith - ROUNDING &&
    range.high > comparedWith + ROUNDING
  if (crosses) return "change"
  if (range.high - range.low > threshold + ROUNDING) return "rate"
  return null
}

/**
 * Why a number built on these trials is shaky. A trial that is both stale and undecided
 * counts under each reason, so the counts can add up to more than the shaky trials.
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
  const graded = trials.filter(isGraded).length

  const reasons: TrustReason[] = []
  if (stale > 0) reasons.push({ reason: "stale", count: stale })
  if (undecided > 0) reasons.push({ reason: "undecided", count: undecided })
  if (graded < MIN_TRIALS) reasons.push({ reason: "few-trials", count: graded })
  return reasons
}
