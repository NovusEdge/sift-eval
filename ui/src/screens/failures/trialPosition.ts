import type { TrialListItem } from "@/lib/api"
import { failuresGrid } from "@/lib/data/grid"

export type TrialPosition = {
  /** Counts from 1 within the trial's cell. */
  repeat: number
  repeats: number
  /** What the counter, previous, next and the picker all go through. */
  set: readonly TrialListItem[]
  /** True when the set is a finding's walk, false when it is the trial's cell. */
  isWalk: boolean
  /** Where the trial stands in the set, from 1. */
  step: number
  previous: TrialListItem | null
  next: TrialListItem | null
}

/**
 * Where a trial stands among these trials. Its set is the `walk` that holds it, as a finding's
 * trials do, and else the repeats of its task and config. Null when it is not among `trials`.
 */
export function trialPosition(
  trials: readonly TrialListItem[],
  trialId: string,
  walk?: readonly TrialListItem[]
): TrialPosition | null {
  const isWanted = (trial: TrialListItem) => trial.trial_id === trialId
  const cell = cellsOf(trials).find((candidate) => candidate.some(isWanted))
  if (!cell) return null
  const heldWalk = walk?.some(isWanted) ? walk : null
  const set = heldWalk ?? cell
  const index = set.findIndex(isWanted)
  return {
    repeat: cell.findIndex(isWanted) + 1,
    repeats: cell.length,
    set,
    isWalk: heldWalk !== null,
    step: index + 1,
    previous: set[index - 1] ?? null,
    next: set[index + 1] ?? null,
  }
}

export type PickerRow = {
  trial: TrialListItem
  /** The trial's number in its cell, or null when the set has no other trial of that cell. */
  repeat: number | null
}

/** The rows of the set, numbered among all of `trials`, not among the set's own. */
export function pickerRows(
  trials: readonly TrialListItem[],
  set: readonly TrialListItem[]
): PickerRow[] {
  const inSet = new Set(set.map((trial) => trial.trial_id))
  const repeatOf = new Map<string, number | null>()
  for (const cell of cellsOf(trials)) {
    const isAlone = cell.filter((t) => inSet.has(t.trial_id)).length < 2
    cell.forEach((trial, index) =>
      repeatOf.set(trial.trial_id, isAlone ? null : index + 1)
    )
  }
  return set.map((trial) => ({
    trial,
    repeat: repeatOf.get(trial.trial_id) ?? null,
  }))
}

/** The trials of each task and config, each in the order they ran. */
function cellsOf(trials: readonly TrialListItem[]): TrialListItem[][] {
  return failuresGrid(trials).rows.flatMap((row) =>
    row.cells.map((cell) => cell.trials)
  )
}
