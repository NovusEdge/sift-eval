import { type KeyboardEvent, useMemo, useState } from "react"

import { VerdictMark } from "@/components/sift/VerdictMark"
import type { TrialListItem, TrialVerdict } from "@/lib/api"
import { failuresGrid, type GridCell } from "@/lib/data/grid"
import { isGraded } from "@/lib/data/passRate"
import { navigate, trialPath, useRoute } from "@/lib/route"
import { cn } from "@/lib/utils"

import { markOf } from "./markOf"
import { nextMark } from "./nextMark"

const LEGEND: { verdict: TrialVerdict; label: string }[] = [
  { verdict: "fail", label: "failed" },
  { verdict: "uncertain", label: "undecided" },
  { verdict: "pass", label: "passed" },
]
const NO_VERDICT = { verdict: "ungraded", label: "no verdict" } as const

// Three lines of marks in the narrowest column. A cell wraps its marks, so 200 of them
// would make its row taller than the window.
const MOST_MARKS = 20

/** A cell with only the marks that are drawn, and the count of its older trials that are not. */
type DrawnCell = GridCell & { notDrawn: number }

const drawnCell = (cell: GridCell): DrawnCell => ({
  ...cell,
  trials: cell.trials.slice(-MOST_MARKS),
  notDrawn: Math.max(0, cell.trials.length - MOST_MARKS),
})

/**
 * Tasks against configs, one mark for each trial, up to the newest 20 of a cell. A mark opens
 * its trial. The marks are one tab stop: Tab enters at the last focused one, and the arrow
 * keys, Home and End move between them.
 */
export function TaskGrid({ trials }: { trials: TrialListItem[] }) {
  const { configs, rows } = useMemo(() => {
    const grid = failuresGrid(trials)
    const drawn = grid.rows.map((row) => ({
      ...row,
      cells: row.cells.map(drawnCell),
    }))
    return { configs: grid.configs, rows: drawn }
  }, [trials])
  const route = useRoute()
  const openTrialId = route.screen === "trial" ? route.trialId : null
  const legend = trials.every(isGraded) ? LEGEND : [...LEGEND, NO_VERDICT]

  const [focusedTrialId, setFocusedTrialId] = useState<string | null>(null)
  const inOrder = rows.flatMap((row) => row.cells.flatMap((c) => c.trials))
  // A refetch can drop the focused trial, and without this the grid would have no tab stop.
  const tabStop =
    inOrder.find((trial) => trial.trial_id === focusedTrialId) ?? inOrder[0]

  function moveFocus(event: KeyboardEvent<HTMLTableElement>) {
    const { key, target, currentTarget } = event
    // With a modifier the key belongs to the browser: Alt and Left goes back.
    if (event.altKey || event.ctrlKey || event.metaKey) return
    const trialId = trialIdOf(target)
    const next = trialId && nextMark(rows, trialId, key)
    if (!next) return
    event.preventDefault()
    markOf(next.trial_id, currentTarget)?.focus()
  }

  return (
    <section
      aria-label="By task"
      className="flex min-h-0 min-w-0 flex-col gap-4 rounded-sm border border-line bg-surface px-3 pt-3 pb-5 text-sm"
    >
      {/* The scroll padding keeps a mark that gets the focus clear of the sticky header. */}
      <div className="min-h-0 flex-1 scroll-pt-16 [scrollbar-width:thin] overflow-auto px-3">
        <table
          onFocus={({ target }) => setFocusedTrialId(trialIdOf(target))}
          onKeyDown={moveFocus}
          className="w-full border-separate border-spacing-0"
        >
          <thead className="sticky top-0 z-10 bg-surface">
            <tr className="text-left [&>th]:h-12 [&>th]:border-b [&>th]:border-line">
              <th scope="col" className="font-normal text-muted">
                By task
              </th>
              {configs.map((config) => (
                <th
                  key={config}
                  scope="col"
                  className="px-3 font-mono text-base font-normal whitespace-nowrap"
                >
                  {config} <FailedCount config={config} trials={trials} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ task, passRate, cells }) => (
              <tr
                key={task}
                className="h-[clamp(56px,9svh,80px)] [&:not(:last-child)>*]:border-b [&>*]:border-line"
              >
                <th
                  scope="row"
                  className={cn(
                    "pr-3 text-left font-mono font-normal whitespace-nowrap",
                    passRate === 1 && "text-muted"
                  )}
                >
                  {task}
                </th>
                {cells.map((cell) => (
                  <td key={cell.config}>
                    <Cell
                      task={task}
                      cell={cell}
                      openTrialId={openTrialId}
                      tabStopId={tabStop.trial_id}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <footer className="mx-3 flex flex-wrap justify-between gap-x-6 gap-y-2 border-t border-line pt-4 font-mono text-xs text-muted">
        <ul className="flex flex-wrap gap-x-6 gap-y-2">
          {legend.map(({ verdict, label }) => (
            <li key={verdict} className="flex items-center gap-2">
              <span aria-hidden className="flex">
                <VerdictMark verdict={verdict} size={10} />
              </span>
              {label}
            </li>
          ))}
        </ul>
        <span>one mark per trial · passed / trials · arrow keys move</span>
      </footer>
    </section>
  )
}

/** The trial of the mark an event came from. */
function trialIdOf(target: EventTarget): string | null {
  const mark = (target as Element).closest<HTMLElement>("[data-trial-id]")
  return mark?.dataset.trialId ?? null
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
    <span title={`${failed} failed`} className="pl-1 text-sm text-fail">
      {failed}
      <span className="sr-only"> failed</span>
    </span>
  )
}

function Cell({
  task,
  cell: { config, trials, passed, notDrawn },
  openTrialId,
  tabStopId,
}: {
  task: string
  cell: DrawnCell
  openTrialId: string | null
  /** The one trial of the grid whose mark Tab reaches. */
  tabStopId: string
}) {
  if (trials.length === 0) return null
  const isOpen = trials.some((trial) => trial.trial_id === openTrialId)
  const total = notDrawn + trials.length
  return (
    <div
      className={cn(
        "flex w-fit items-center gap-4 rounded-sm border border-transparent px-[11px] py-2",
        isOpen && "border-accent bg-raised"
      )}
    >
      {notDrawn > 0 && (
        <span
          title={`${notDrawn} earlier trials have no mark. A batch or date filter shows them.`}
          className="font-mono text-xs text-muted"
        >
          +{notDrawn}
          <span className="sr-only"> earlier trials without a mark</span>
        </span>
      )}
      <ul className="flex min-w-28 flex-wrap gap-[5px]">
        {trials.map((trial, index) => (
          <li
            key={trial.trial_id}
            data-trial-id={trial.trial_id}
            className="flex"
          >
            <VerdictMark
              verdict={trial.verdict}
              subject={`${task}, ${config}, repeat ${notDrawn + index + 1}`}
              tabIndex={trial.trial_id === tabStopId ? 0 : -1}
              onClick={() => navigate(trialPath(task, config, trial.trial_id))}
            />
          </li>
        ))}
      </ul>
      <span
        title={`${passed} of ${total} passed`}
        className="font-mono text-xs text-muted"
      >
        {passed}/{total}
      </span>
    </div>
  )
}
