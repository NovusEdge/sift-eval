import type { TrialListItem } from "@/lib/api"
import {
  isGraded,
  isShaky,
  passRateRange,
  type ShakyTrials,
  shakyTrialIds,
} from "@/lib/data/passRate"
import { trustMark, type TrustReason, trustReasons } from "@/lib/data/trust"

/** The props of the `TrustMark` beside a number, counted over the trials behind it. */
export type RowWarning = { reasons: TrustReason[]; shakyTrials?: number }

export function warningOver(
  trials: readonly TrialListItem[],
  summary: ShakyTrials
): RowWarning {
  const shakyIds = shakyTrialIds(summary)
  const shaky = trials.filter((trial) => isShaky(trial, shakyIds))
  return {
    reasons: trustReasons(trials, summary),
    shakyTrials: shaky.length || undefined,
  }
}

/**
 * The warning for the change from a previous batch, or null when it can be relied on. A
 * change is built on two batches, so too few trials in the previous one count as well.
 */
export function changeWarning(
  trials: readonly TrialListItem[],
  previous: { rate: number; trials: readonly TrialListItem[] },
  summary: ShakyTrials
): RowWarning | null {
  const range = passRateRange(trials, shakyTrialIds(summary))
  if (!range) return null
  const mark = trustMark({
    range,
    trials,
    // A wide range alone does not change which way the arrow points.
    threshold: Infinity,
    comparedWith: previous.rate,
  })
  const isPreviousThin = hasTooFewTrials(previous.trials)
  if (!mark && !isPreviousThin) return null
  const warning = warningOver(trials, summary)
  if (!isPreviousThin) return warning
  const thinPrevious = {
    reason: "graded in the batch before, too few to rely on",
    count: previous.trials.filter(isGraded).length,
  }
  return { ...warning, reasons: [...warning.reasons, thinPrevious] }
}

/** Asks `trustMark`, so that the number of trials that is enough is stated once. */
function hasTooFewTrials(trials: readonly TrialListItem[]): boolean {
  const range = { rate: 0, low: 0, high: 0 }
  const mark = trustMark({ range, trials, threshold: 0, comparedWith: null })
  return mark === "few-trials"
}
