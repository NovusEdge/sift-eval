import { useMemo } from "react"

import {
  nextMarkByPosition,
  useMarkNavigation,
} from "@/components/sift/charts/useMarkNavigation"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { TrialListItem } from "@/lib/api"
import { failuresGrid, type GridCell } from "@/lib/data/grid"
import { isGraded } from "@/lib/data/passRate"
import { navigate, trialPath } from "@/lib/route"
import { cn } from "@/lib/utils"

/** The task column, which stays in place while the configs scroll sideways under it. */
const TASK_COLUMN = "sticky left-0 z-10 bg-surface pr-6 font-mono"

/**
 * Tasks against configs, worst task first: passed over graded trials of each cell. The cells
 * are one tab stop, and the arrow keys, Home and End move between them.
 */
export function TaskTable({ trials }: { trials: TrialListItem[] }) {
  const { configs, rows } = useMemo(() => failuresGrid(trials), [trials])
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    rows.flatMap(({ cells }) =>
      cells.filter((cell) => cell.trials.length > 0).map(cellId)
    ),
    nextMarkByPosition
  )
  return (
    <section
      aria-label="By task"
      // The scroll padding keeps a focused cell clear of the sticky task column, and the
      // padding under the table keeps the scroll bar off its last row.
      className="min-w-0 rounded-sm border border-line bg-surface px-6 py-4 text-sm *:scroll-pl-56 *:[scrollbar-width:thin] *:pb-4"
      {...navigationProps}
    >
      <Table>
        <TableHeader>
          <TableRow className="border-line hover:bg-transparent">
            <TableHead
              scope="col"
              className={cn(
                TASK_COLUMN,
                "pl-0 font-sans font-normal text-muted"
              )}
            >
              By task · passed / graded
            </TableHead>
            {configs.map((config) => (
              <TableHead
                key={config}
                scope="col"
                className="font-mono font-normal"
              >
                {config} <FailedCount config={config} trials={trials} />
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map(({ task, passRate, cells }) => (
            <TableRow
              key={task}
              data-mark-row
              className="h-8 border-line hover:bg-transparent"
            >
              <TableHead
                scope="row"
                className={cn(
                  TASK_COLUMN,
                  "h-8 pl-0 font-normal",
                  (passRate === 1 || passRate === null) && "text-muted"
                )}
              >
                {task}
              </TableHead>
              {cells.map((cell) => (
                <TableCell
                  key={cell.config}
                  data-mark-id={
                    cell.trials.length > 0 ? cellId(cell) : undefined
                  }
                  className="py-0 font-mono"
                >
                  <Cell
                    task={task}
                    cell={cell}
                    tabIndex={
                      cell.trials.length > 0 ? tabIndexOf(cellId(cell)) : -1
                    }
                  />
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  )
}

/** A cell with trials is named by its first: no two cells share a trial. */
const cellId = (cell: GridCell) => cell.trials[0].trial_id

/** Opens the cell's first trial that did not pass, or its first when all of them did. */
function Cell({
  task,
  cell: { config, trials, passed },
  tabIndex,
}: {
  task: string
  cell: GridCell
  tabIndex: number
}) {
  if (trials.length === 0) return null
  const graded = trials.filter(isGraded).length
  const toOpen = trials.find((trial) => trial.verdict !== "pass") ?? trials[0]
  const text =
    graded === 0 ? `no verdict ${trials.length}` : `${passed}/${graded}`
  const meaning =
    graded === 0
      ? `no verdict on ${trials.length}`
      : `${passed} of ${graded} passed`
  return (
    <button
      type="button"
      tabIndex={tabIndex}
      title={meaning}
      aria-label={`${task}, ${config}: ${meaning}`}
      onClick={() => navigate(trialPath(task, config, toOpen.trial_id))}
      className={cn(
        "-mx-1.5 cursor-pointer rounded-sm px-1.5 py-0.5 outline-ring hover:bg-raised focus-visible:outline-2",
        graded === 0 && "text-muted"
      )}
    >
      {text}
    </button>
  )
}

function FailedCount({
  config,
  trials,
}: {
  config: string
  trials: TrialListItem[]
}) {
  const failed = trials.filter(
    (trial) => trial.config_slug === config && trial.verdict === "fail"
  ).length
  if (failed === 0) return null
  return (
    <span title={`${failed} failed`} className="pl-1 text-fail">
      {failed}
      <span className="sr-only"> failed</span>
    </span>
  )
}
