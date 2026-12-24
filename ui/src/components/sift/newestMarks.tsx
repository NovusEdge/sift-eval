import type { TrialListItem } from "@/lib/api"

// Three lines of marks in the narrowest column of the Failures grid. A cell wraps its marks,
// so 200 of them would make its row taller than the window.
export const MOST_MARKS = 20

/** The trials of a cell that get a mark, and the count of its older ones that do not. */
export function newestMarks(trials: TrialListItem[]) {
  return {
    drawn: trials.slice(-MOST_MARKS),
    notDrawn: Math.max(0, trials.length - MOST_MARKS),
  }
}

export function NotDrawnCount({ count }: { count: number }) {
  if (count === 0) return null
  return (
    <span
      title={`${count} earlier trials have no mark. A batch or date filter shows them.`}
      className="font-mono text-xs text-muted"
    >
      +{count}
      <span className="sr-only"> earlier trials without a mark</span>
    </span>
  )
}
