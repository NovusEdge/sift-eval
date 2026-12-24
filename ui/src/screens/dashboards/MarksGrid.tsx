import { useMarkNavigation } from "@/components/sift/charts/useMarkNavigation"
import { formatDay } from "@/components/sift/format"
import {
  MOST_MARKS,
  newestMarks,
  NotDrawnCount,
} from "@/components/sift/newestMarks"
import { useTrialHoverCard } from "@/components/sift/useTrialHoverCard"
import { VerdictMark } from "@/components/sift/VerdictMark"
import type { TrialListItem, TrialVerdict } from "@/lib/api"
import { type Currency, formatCost } from "@/lib/data/cost"
import { nextMark } from "@/screens/failures/nextMark"

import { measureValue, type TrialGrid } from "./chartData"
import type { MeasureId } from "./chartDefinition"

const LEGEND: { label: string; verdicts: TrialVerdict[] }[] = [
  { label: "failed", verdicts: ["fail"] },
  { label: "undecided", verdicts: ["uncertain"] },
  { label: "passed", verdicts: ["pass"] },
  { label: "no verdict", verdicts: ["ungraded", "error"] },
]

const FIGURE_MEANING: Record<MeasureId, string> = {
  "pass-rate": "passed / trials",
  "average-cost": "average cost of one trial",
  trials: "trials",
  failures: "failed trials",
}

/** Two groupings against each other, one mark for each trial. A mark opens its trial. */
export function MarksGrid({
  grid: { columns, rows },
  measure,
  currency,
  onTrialOpen,
}: {
  grid: TrialGrid
  /** What the figure beside each cell's marks says. */
  measure: MeasureId
  currency: Currency
  onTrialOpen: (trial: TrialListItem) => void
}) {
  const trials = rows.flatMap(({ cells }) => cells.flatMap((c) => c.trials))
  // The figure of a cell covers all of its trials, the marks and arrow keys only the drawn.
  const drawnRows = rows.map((row) => ({
    ...row,
    cells: row.cells.map((cell) => ({
      ...cell,
      trials: newestMarks(cell.trials).drawn,
    })),
  }))
  // Not by position: the marks of a cell wrap onto several lines in a narrow tile.
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    drawnRows.flatMap(({ cells }) =>
      cells.flatMap((c) => c.trials.map(({ trial_id }) => trial_id))
    ),
    (id, key) => nextMark(drawnRows, id, key)?.trial_id ?? null
  )
  const { hoverProps, card } = useTrialHoverCard(trials)
  const legend = LEGEND.filter(({ verdicts }) =>
    trials.some(({ verdict }) => verdicts.includes(verdict))
  )

  return (
    <div className="flex size-full min-h-0 flex-col gap-4">
      {/* The scroll padding keeps a mark that gets the focus clear of the sticky header. */}
      <div className="min-h-0 flex-1 scroll-pt-10 [scrollbar-width:thin] overflow-auto">
        <table
          className="w-full border-separate border-spacing-0 font-mono"
          {...navigationProps}
          {...hoverProps}
        >
          <thead className="sticky top-0 z-10 bg-surface">
            <tr className="text-left [&>*]:h-8 [&>*]:border-b [&>*]:border-line">
              <td />
              {columns.map(({ key, label }) => (
                <th
                  key={key}
                  scope="col"
                  className="px-2 font-normal whitespace-nowrap"
                >
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ task: key, label, cells }) => (
              <tr
                key={key}
                className="h-10 [&:not(:last-child)>*]:border-b [&>*]:border-line"
              >
                <th
                  scope="row"
                  className="pr-2 text-left font-normal whitespace-nowrap"
                >
                  {label}
                </th>
                {cells.map(({ config: columnKey, trials: own }) => {
                  const { drawn, notDrawn } = newestMarks(own)
                  return (
                    <td key={columnKey} className="px-2 py-1">
                      {own.length > 0 && (
                        <div className="flex items-center gap-3">
                          <NotDrawnCount count={notDrawn} />
                          <ul className="flex flex-wrap gap-1">
                            {drawn.map((trial) => (
                              <li
                                key={trial.trial_id}
                                data-mark-id={trial.trial_id}
                                data-trial-id={trial.trial_id}
                                className="flex"
                              >
                                <VerdictMark
                                  verdict={trial.verdict}
                                  subject={`Open ${trial.task} with ${trial.config_slug}, ${formatDay(trial.started_at)}`}
                                  tabIndex={tabIndexOf(trial.trial_id)}
                                  onClick={() => onTrialOpen(trial)}
                                  hasHoverCard
                                />
                              </li>
                            ))}
                          </ul>
                          <span className="text-xs text-muted">
                            {cellFigure(own, measure, currency)}
                          </span>
                        </div>
                      )}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap justify-between gap-x-6 gap-y-2 font-mono text-xs text-muted">
        <ul className="flex flex-wrap gap-x-6 gap-y-2">
          {legend.map(({ label, verdicts }) => (
            <li key={label} className="flex items-center gap-2">
              <span aria-hidden className="flex">
                <VerdictMark verdict={verdicts[0]} size={10} />
              </span>
              {label}
            </li>
          ))}
        </ul>
        <span>
          one mark per trial, newest {MOST_MARKS} · {FIGURE_MEANING[measure]} ·
          arrow keys move
        </span>
      </div>
      {card}
    </div>
  )
}

/**
 * Passes over trials in place of a pass rate: most cells hold too few trials for a rate, and
 * each of those would need a warning mark.
 */
function cellFigure(
  trials: TrialListItem[],
  measure: MeasureId,
  currency: Currency
): string {
  if (measure === "pass-rate") {
    const passed = trials.filter(({ verdict }) => verdict === "pass").length
    return `${passed}/${trials.length}`
  }
  const value = measureValue(trials, measure)
  if (value === null) return "?"
  return measure === "average-cost"
    ? formatCost(value, currency)
    : String(value)
}
