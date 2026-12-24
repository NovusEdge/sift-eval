import type { TrialListItem } from "@/lib/api"
import { failuresGrid } from "@/lib/data/grid"

export type TrialPosition = {
  /** Counts from 1 within the trial's cell. */
  repeat: number
  repeats: number
  previous: TrialListItem | null
  next: TrialListItem | null
}

/**
 * Where a trial stands in the grid of these trials. Previous and next go through its cell, then
 * to the neighbouring cell, row by row. Null when the trial is not among them.
 */
export function trialPosition(
  trials: readonly TrialListItem[],
  trialId: string
): TrialPosition | null {
  const cells = failuresGrid(trials).rows.flatMap((row) => row.cells)
  const isWanted = (trial: TrialListItem) => trial.trial_id === trialId
  const cell = cells.find((candidate) => candidate.trials.some(isWanted))
  if (!cell) return null
  const inOrder = cells.flatMap((candidate) => candidate.trials)
  const index = inOrder.findIndex(isWanted)
  return {
    repeat: cell.trials.findIndex(isWanted) + 1,
    repeats: cell.trials.length,
    previous: inOrder[index - 1] ?? null,
    next: inOrder[index + 1] ?? null,
  }
}
