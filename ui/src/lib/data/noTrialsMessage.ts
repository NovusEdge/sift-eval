import type { TrialListItem } from "../api"

/** Why a screen has no trials to show, or false when it has some. */
export function noTrialsMessage(
  /** Every trial of the eval, whatever the filters. */
  evalTrials: readonly TrialListItem[],
  shownTrials: readonly TrialListItem[]
): string | false {
  if (shownTrials.length > 0) return false
  return evalTrials.length === 0
    ? "No trials yet. sift run records them."
    : "No trials match these filters."
}
