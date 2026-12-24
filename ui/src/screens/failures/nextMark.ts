import type { TrialListItem } from "@/lib/api"
import type { GridRow } from "@/lib/data/grid"

/**
 * The trial whose mark a key moves to, or null when the key moves nowhere. Left and right walk
 * one row, through its cells. Up and down keep the config and the repeat, or take the last
 * repeat of a shorter cell, and pass over rows where the config has no trial.
 */
export function nextMark(
  rows: readonly GridRow[],
  trialId: string,
  key: string
): TrialListItem | null {
  const isCurrent = (trial: TrialListItem) => trial.trial_id === trialId
  const rowIndex = rows.findIndex((row) =>
    row.cells.some((cell) => cell.trials.some(isCurrent))
  )
  if (rowIndex === -1) return null
  const { cells } = rows[rowIndex]
  const column = cells.findIndex((cell) => cell.trials.some(isCurrent))
  const repeat = cells[column].trials.findIndex(isCurrent)
  const inRow = cells.flatMap((cell) => cell.trials)
  const indexInRow = inRow.findIndex(isCurrent)

  const nearestInColumn = (candidates: readonly GridRow[]) => {
    const row = candidates.find(({ cells }) => cells[column].trials.length > 0)
    const trials = row?.cells[column].trials
    return trials?.[Math.min(repeat, trials.length - 1)] ?? null
  }

  switch (key) {
    case "ArrowLeft":
      return inRow[indexInRow - 1] ?? null
    case "ArrowRight":
      return inRow[indexInRow + 1] ?? null
    case "ArrowUp":
      return nearestInColumn(rows.slice(0, rowIndex).reverse())
    case "ArrowDown":
      return nearestInColumn(rows.slice(rowIndex + 1))
    case "Home":
      return inRow[0]
    case "End":
      return inRow[inRow.length - 1]
    default:
      return null
  }
}
