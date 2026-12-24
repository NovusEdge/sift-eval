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
 * The warning for the change from a previous batch to these trials, or null when it needs
 * none. It needs one when shaky trials could reverse it, or when either batch has too few.
 */
export function changeWarning(
  trials: readonly TrialListItem[],
  previous: { rate: number; trials: readonly TrialListItem[] },
  summary: ShakyTrials
): TrustWarning | null {
  const range = passRateRange(trials, shakyTrialIds(summary))
  if (!range) return null
  const isPreviousTooSmall = hasTooFewTrials(previous.trials)
  const needsWarning =
    isPreviousTooSmall ||
    hasTooFewTrials(trials) ||
    crosses(range, previous.rate)
  if (!needsWarning) return null
  const warning = warningOver(trials, summary)
  if (!isPreviousTooSmall) return warning
  const tooSmall = {
    reason: "graded in the batch before, too few to rely on",
    count: previous.trials.filter(isGraded).length,
  }
  return { ...warning, reasons: [...warning.reasons, tooSmall] }
}
