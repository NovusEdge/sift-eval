import { Tooltip } from "@base-ui/react/tooltip"
import type { ReactNode } from "react"

import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import { ConfigLogo } from "@/components/sift/ModelName"
import type { TrialListItem } from "@/lib/api"
import {
  comparedCount,
  type Consistency,
  REPEAT_STATES,
  type RepeatState,
  type TaskRepeats,
} from "@/lib/data/consistency"
import type { Filters } from "@/lib/filters"
import { Link, navigate, trialPath } from "@/lib/route"
import { cn } from "@/lib/utils"

import { RepeatFill, RepeatLegend } from "./RepeatFill"
import { REPEAT_HEADS, REPEAT_NAMES } from "./repeatStates"
import { nextMarkByPosition, useMarkNavigation } from "./useMarkNavigation"

/** The narrowest piece that a pointer still hits, and the gap between two, in px. */
const MIN_PIECE = 8
const PIECE_GAP = 2
/** A row and the gap under it, and the head with its gap, in px. */
const ROW_PITCH = 32
const HEAD_PITCH = 24
/** The tasks a segment's tooltip names before it counts the rest. */
const NAMED_TASKS = 8

const NAME = "min-w-0 truncate text-left"
const NAME_LINK = cn(
  NAME,
  "cursor-pointer underline decoration-line underline-offset-4 outline-ring hover:decoration-text focus-visible:outline-2"
)

/** One piece of a bar: a task, or with too many tasks for that, every task of a state. */
type Piece = { id: string; state: RepeatState; tasks: TaskRepeats[] }

/**
 * How the repeats of each config's tasks agree: a bar for each config, cut into one piece for
 * each task with two or more graded runs, the tasks of a state side by side. Draws nothing
 * without rows.
 */
export function ConsistencyBars({
  rows,
  trials,
  isExpanded,
  isStatic,
  maxRows,
  pickedConfig,
  onNameClick,
  onExpand,
  rangeFilter,
}: {
  rows: Consistency[]
  /** Those the rows count, for the mark before each name. */
  trials?: readonly TrialListItem[]
  /** Every row, scrolling down. Else only the rows that fit, and a count of the rest. */
  isExpanded?: boolean
  /** For a preview: nothing takes the pointer or the focus. */
  isStatic?: boolean
  /** The rows of a tile that is as high as its content. Without it the box is measured. */
  maxRows?: number
  /** The config a filter shows alone. The other rows stay, greyed. */
  pickedConfig?: string
  /** For Failures: a name sets the config filter. Elsewhere an expanded name is a link there. */
  onNameClick?: (config: string) => void
  /** Opens the expanded view, from a tile. */
  onExpand?: () => void
  /** The expanded chart's time range, for that link. */
  rangeFilter?: Filters
}) {
  const { ref: listRef, size: listSize } =
    useChartDimensions<HTMLUListElement>()
  const { ref: barRef, size: barSize } = useChartDimensions<HTMLSpanElement>()
  const fitting =
    maxRows ??
    Math.max(1, Math.floor((listSize.height - HEAD_PITCH + 8) / ROW_PITCH))
  const shown = isExpanded ? rows : rows.slice(0, fitting)
  // Every bar is cut the same way, so one config with many tasks decides for all.
  const mostPieces = Math.max(0, ...shown.map(comparedCount))
  const isCutByTask =
    mostPieces * (MIN_PIECE + PIECE_GAP) - PIECE_GAP <= barSize.width
  const piecesOf = (row: Consistency): Piece[] =>
    REPEAT_STATES.flatMap((state) =>
      isCutByTask
        ? row[state].map((task) => ({
            id: `${row.config}/${task.task}`,
            state,
            tasks: [task],
          }))
        : row[state].length > 0
          ? [{ id: `${row.config}/${state}`, state, tasks: row[state] }]
          : []
    )
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    shown.flatMap((row) => piecesOf(row).map(({ id }) => id)),
    nextMarkByPosition
  )

  /** A segment of several tasks has no one trial to open: it goes one step closer instead. */
  function open(config: string, { tasks }: Piece) {
    if (tasks.length === 1) {
      navigate(trialPath(tasks[0].task, config, tasks[0].opens))
    } else if (onExpand && !isExpanded) onExpand()
    else if (onNameClick) onNameClick(config)
    else navigate("/failures", { filters: { config, ...rangeFilter } })
  }

  if (rows.length === 0) return null
  const hidden = rows.length - shown.length

  return (
    <div className="@container flex h-full min-h-0 flex-col justify-between gap-3 font-mono">
      {/* The padding keeps a focused outline inside the scrolling box. */}
      <ul
        ref={listRef}
        {...navigationProps}
        className={cn(
          "-m-1 grid min-h-0 flex-1 content-start gap-x-2 gap-y-2 overflow-x-hidden p-1 text-sm",
          "grid-cols-[minmax(0,auto)_minmax(45%,1fr)]",
          "@min-[460px]:grid-cols-[minmax(0,auto)_minmax(30%,1fr)_repeat(3,2.75rem)]",
          isExpanded ? "overflow-y-auto" : "overflow-y-hidden"
        )}
      >
        <li
          aria-hidden
          className={cn(
            "col-span-full grid h-4 grid-cols-subgrid text-right font-sans text-xs text-muted",
            isExpanded && "sticky -top-1 z-10 bg-surface"
          )}
        >
          <span />
          <span ref={barRef} />
          {REPEAT_STATES.map((state) => (
            <span key={state} className="hidden @min-[460px]:block">
              {REPEAT_HEADS[state]}
            </span>
          ))}
        </li>
        {shown.map((row) => {
          const { config } = row
          const compared = comparedCount(row)
          const isPicked = config === pickedConfig
          const dimmed = cn(
            "transition-opacity motion-reduce:transition-none",
            pickedConfig !== undefined && !isPicked && "opacity-40"
          )
          const counts = REPEAT_STATES.map(
            (state) => `${REPEAT_NAMES[state]} ${row[state].length}`
          ).join(", ")
          return (
            <li
              key={config}
              className={cn(
                "col-span-full grid h-6 grid-cols-subgrid items-center",
                dimmed
              )}
            >
              <span className="flex min-w-0 items-center gap-2">
                <span className="flex w-4 shrink-0 justify-center">
                  <ConfigLogo config={config} trials={trials} />
                </span>
                {isStatic || (!onNameClick && !isExpanded) ? (
                  <span title={config} className={NAME}>
                    {config}
                  </span>
                ) : onNameClick ? (
                  <button
                    type="button"
                    title={
                      isPicked
                        ? "Show every config again"
                        : `Show only ${config}`
                    }
                    aria-pressed={isPicked}
                    onClick={() => onNameClick(config)}
                    className={NAME_LINK}
                  >
                    {config}
                  </button>
                ) : (
                  <Link
                    to="/failures"
                    filters={{ config, ...rangeFilter }}
                    title={`Open ${config}'s tasks in Failures`}
                    className={NAME_LINK}
                  >
                    {config}
                  </Link>
                )}
              </span>
              <span
                data-mark-row
                // Without buttons the bar is one picture, and its name carries the counts.
                role={isStatic ? "img" : "group"}
                aria-label={
                  compared === 0
                    ? `${config}: ?`
                    : `${config}, tasks: ${counts}`
                }
                className="flex h-6 min-w-0 items-center"
                style={{ gap: PIECE_GAP }}
              >
                {compared === 0 && (
                  // Where the columns are left out, nothing else would say it.
                  <span
                    aria-hidden
                    className="text-xs text-muted @min-[460px]:hidden"
                  >
                    ?
                  </span>
                )}
                {piecesOf(row).map((piece) => (
                  <span
                    key={piece.id}
                    data-mark-id={isStatic ? undefined : piece.id}
                    className="flex min-w-0"
                    style={{
                      flex: `${piece.tasks.length} 1 0`,
                      // A state with few of many tasks still has a segment to hit.
                      minWidth: isCutByTask ? undefined : MIN_PIECE,
                    }}
                  >
                    {isStatic ? (
                      <RepeatFill state={piece.state} className="h-3 w-full" />
                    ) : (
                      <PieceButton
                        config={config}
                        piece={piece}
                        tabIndex={tabIndexOf(piece.id)}
                        onClick={() => open(config, piece)}
                      />
                    )}
                  </span>
                ))}
              </span>
              {REPEAT_STATES.map((state) => (
                <span
                  key={state}
                  // The bar's name says the same. Under 460px these would cut the names off.
                  aria-hidden
                  className={cn(
                    "hidden text-right text-xs @min-[460px]:block",
                    (compared === 0 || row[state].length === 0) && "text-muted"
                  )}
                >
                  {compared === 0 ? "?" : row[state].length}
                </span>
              ))}
            </li>
          )
        })}
      </ul>
      <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-1">
        <RepeatLegend />
        {hidden > 0 &&
          (isStatic ? (
            <span className="text-xs text-muted">{hidden} more</span>
          ) : (
            <button
              type="button"
              onClick={onExpand}
              className="cursor-pointer text-xs text-muted underline decoration-line underline-offset-4 outline-ring hover:text-text focus-visible:outline-2"
            >
              {hidden} more
            </button>
          ))}
      </div>
    </div>
  )
}

/** Opens its tooltip on hover and on keyboard focus. */
function PieceButton({
  config,
  piece: { state, tasks },
  tabIndex,
  onClick,
}: {
  config: string
  piece: Piece
  tabIndex: number
  onClick: () => void
}) {
  const passedOf = ({ passed, graded }: TaskRepeats) =>
    `${passed} of ${graded} passed`
  const isOneTask = tasks.length === 1
  const unnamed = tasks.length - NAMED_TASKS
  let tip: ReactNode
  if (isOneTask) {
    tip = (
      <>
        <span>{tasks[0].task}</span>
        <span className="text-muted">{config}</span>
        <span className="flex items-center gap-2">
          <RepeatFill state={state} className="size-2.5" />
          {passedOf(tasks[0])}
        </span>
      </>
    )
  } else {
    tip = (
      <>
        <span>{config}</span>
        <span className="flex items-center gap-2 text-muted">
          <RepeatFill state={state} className="size-2.5" />
          {REPEAT_NAMES[state]} · {tasks.length} tasks
        </span>
        <span className="grid grid-cols-[auto_auto] gap-x-4">
          {tasks.slice(0, NAMED_TASKS).map((task) => (
            <span key={task.task} className="contents">
              <span>{task.task}</span>
              <span className="text-right text-muted">{passedOf(task)}</span>
            </span>
          ))}
        </span>
        {unnamed > 0 && <span className="text-muted">{unnamed} more</span>}
      </>
    )
  }
  return (
    <Tooltip.Root>
      <Tooltip.Trigger
        delay={0}
        type="button"
        tabIndex={tabIndex}
        onClick={onClick}
        aria-label={
          isOneTask
            ? `${tasks[0].task}, ${config}: ${REPEAT_NAMES[state]}, ${passedOf(tasks[0])}`
            : `${config}: ${REPEAT_NAMES[state]}, ${tasks.length} tasks`
        }
        className="flex h-6 w-full cursor-pointer items-center rounded-[1px] outline-ring focus-visible:outline-2"
      >
        <RepeatFill state={state} className="h-3 w-full" />
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Positioner sideOffset={4} className="z-[60]">
          <Tooltip.Popup className="flex max-w-80 flex-col gap-1 rounded-sm border border-line bg-raised px-3 py-2 font-mono text-xs text-text">
            {tip}
          </Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  )
}
