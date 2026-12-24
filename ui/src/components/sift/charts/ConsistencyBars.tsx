import type { CSSProperties } from "react"
import { Progress } from "@/components/fabricui/progress"
import { ConfigLogo } from "@/components/sift/ModelName"
import type { Consistency } from "@/lib/data/consistency"
import type { Filters } from "@/lib/filters"
import { Link } from "@/lib/route"
import { cn } from "@/lib/utils"

import type { TrialListItem } from "@/lib/api"
import { TaskScale } from "./TaskScale"

/** Bar thickness of the first and second segment, in the bar and in the legend. */
const BAR_SIZE = ["lg", "sm"] as const
const SWATCH_HEIGHT = ["h-2", "h-1"]
const NAME_LINK =
  "underline decoration-line underline-offset-4 outline-ring hover:decoration-text focus-visible:outline-2"

/** Which of a config's tasks a segment stands for. No task is in both segments of a bar. */
export type ConsistencySegment =
  "passEvery" | "passSometimes" | "alwaysFail" | "sometimesFail"

type Segment = {
  key: ConsistencySegment
  /** The short name on the bar and in the legend. */
  name: string
  /** Reads after "3 of 8 tasks". */
  label: string
  tasks: string[]
  /** Must stay a hex or rgb() token: the bar's canvas misreads color-mix() and relative colours. */
  color: string
  /** Drawn at part opacity, to stand apart from a first segment of the same colour. */
  isFaint?: boolean
}

/**
 * How evenly each config's repeats of a task agree: on passing, or on failing. Draws
 * nothing without rows.
 */
export function ConsistencyBars({
  rows,
  trials,
  show,
  isExpanded,
  leadConfig,
  pickedConfig,
  onSegmentClick,
  onNameClick,
  rangeFilter,
}: {
  rows: Consistency[]
  /** Those the rows count, for the mark before each name. */
  trials?: readonly TrialListItem[]
  show: "passes" | "failures"
  /** Room for figures on the bars and a scale of tasks, and config names that can be clicked. */
  isExpanded?: boolean
  /** Drawn in the accent when `show` is "passes". */
  leadConfig?: string
  /** The config a filter shows alone. The other rows stay, greyed. */
  pickedConfig?: string
  onSegmentClick?: (config: string, segment: ConsistencySegment) => void
  /** For a chart on Failures: takes a click on an expanded name, which is else a link there. */
  onNameClick?: (config: string) => void
  /** The expanded chart's time range, for that link. */
  rangeFilter?: Filters
}) {
  if (rows.length === 0) return null
  const bars = rows.map((row) => ({
    ...row,
    segments: segmentsOf(row, show, row.config === leadConfig),
  }))
  // The scale's end. Compact bars are each out of their own row's tasks.
  const mostTasks = Math.max(...rows.map((row) => row.tasks))
  // Room past a full bar for its figure and name.
  const gutter = "block pr-[19ch] text-xs"

  return (
    <div className="@container flex h-full flex-col justify-between gap-4 font-mono">
      {/* The padding keeps a focused segment's outline inside the scrolling box. */}
      <ul
        className={cn(
          "-m-1 grid min-h-0 gap-x-3 overflow-y-auto p-1 text-sm",
          isExpanded
            ? "grid-cols-[minmax(0,auto)_minmax(70%,1fr)] content-start gap-y-5"
            : "grid-cols-[minmax(0,auto)_minmax(50%,1fr)] @min-[400px]:grid-cols-[minmax(0,auto)_minmax(50%,1fr)_auto]",
          // The 24px targets already space the clickable rows.
          !isExpanded && !onSegmentClick && "gap-y-3.5"
        )}
      >
        {isExpanded && (
          <li
            aria-hidden
            className="sticky -top-1 z-10 col-span-full grid grid-cols-subgrid bg-surface"
          >
            <span className="self-end text-xs text-muted">tasks</span>
            <span className={gutter}>
              <TaskScale most={mostTasks} />
            </span>
          </li>
        )}
        {bars.map((row) => {
          const { config, tasks, segments } = row
          const count = `${tasks} ${tasks === 1 ? "task" : "tasks"}`
          const label = segments
            .map((segment) => `${segment.tasks.length} ${segment.label}`)
            .join(", ")
          const isPicked = config === pickedConfig
          const isGreyed = pickedConfig !== undefined && !isPicked
          const dimmed = cn(
            "transition-opacity motion-reduce:transition-none",
            isGreyed && "opacity-40"
          )
          return (
            <li
              key={config}
              title={isExpanded ? undefined : `${config}, ${count}: ${label}`}
              className="col-span-full grid grid-cols-subgrid items-center"
            >
              <span className={cn("wrap-anywhere", dimmed)}>
                <ConfigLogo
                  config={config}
                  trials={trials}
                  className="mr-2 inline-block align-middle"
                />
                {!isExpanded ? (
                  config
                ) : onNameClick ? (
                  <button
                    type="button"
                    title={`Show only ${config}`}
                    onClick={() => onNameClick(config)}
                    className={cn(NAME_LINK, "cursor-pointer text-left")}
                  >
                    {config}
                  </button>
                ) : (
                  // The bars count tasks; Failures names them, task by task.
                  <Link
                    to="/failures"
                    filters={{ config, ...rangeFilter }}
                    title={`Open ${config}'s tasks in Failures`}
                    className={NAME_LINK}
                  >
                    {config}
                  </Link>
                )}
                {isExpanded && (
                  <span aria-hidden className="block text-xs text-muted">
                    {count}
                  </span>
                )}
              </span>
              <span
                // An image hides its content from a screen reader, buttons included.
                role={onSegmentClick ? "group" : "img"}
                aria-label={`${config}, ${count}: ${label}`}
                className={cn("flex flex-col", !onSegmentClick && "gap-0.5")}
              >
                {segments.map((segment, position) => {
                  const bar = (
                    <SegmentBar
                      // The engine redraws on a new value or state, not on a new colour.
                      key={segment.color}
                      segment={segment}
                      size={BAR_SIZE[position]}
                      share={(segment.tasks.length / tasks) * 100}
                      isGreyed={isGreyed}
                    />
                  )
                  const drawn = isExpanded ? (
                    <span className={gutter}>
                      <span className="relative flex h-4 items-center">
                        {/* The track ends at this row's tasks, on the shared scale. */}
                        <span
                          className="block"
                          style={{ width: `${(tasks / mostTasks) * 100}%` }}
                        >
                          {bar}
                        </span>
                        <span
                          aria-hidden
                          className={cn(
                            "absolute ml-1.5 bg-surface px-1 leading-4 whitespace-nowrap",
                            dimmed
                          )}
                          style={{
                            left: `${(segment.tasks.length / mostTasks) * 100}%`,
                          }}
                        >
                          {segment.tasks.length}{" "}
                          <span className="text-muted">{segment.name}</span>
                        </span>
                      </span>
                    </span>
                  ) : (
                    bar
                  )
                  if (!onSegmentClick) {
                    return (
                      <span key={segment.key} className="block">
                        {drawn}
                      </span>
                    )
                  }
                  // Two 24px targets, with the bars at the edges where they meet.
                  const target = cn(
                    "flex h-6 flex-col",
                    position === 0 ? "justify-end pb-px" : "justify-start pt-px"
                  )
                  if (segment.tasks.length === 0) {
                    return (
                      <span key={segment.key} className={target}>
                        {drawn}
                      </span>
                    )
                  }
                  const action = `Show only ${config}: ${segment.tasks.length} of ${count} ${segment.label}`
                  return (
                    <button
                      key={segment.key}
                      type="button"
                      title={isPicked ? "Show every config again" : action}
                      aria-label={action}
                      aria-pressed={isPicked}
                      onClick={() => onSegmentClick(config, segment.key)}
                      className={cn(
                        "group cursor-pointer text-left outline-none",
                        target
                      )}
                    >
                      {drawn}
                    </button>
                  )
                })}
              </span>
              {!isExpanded && (
                // The bar's label says the same. A tile under 400px has no room for it.
                <span
                  aria-hidden
                  className={cn(
                    "hidden text-right text-xs whitespace-nowrap text-muted @min-[400px]:block",
                    dimmed
                  )}
                >
                  {segments.map((segment) => segment.tasks.length).join(" + ")}{" "}
                  of {tasks}
                </span>
              )}
            </li>
          )
        })}
      </ul>
      {!isExpanded && (
        <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
          {bars[0].segments.map(({ key, name }, position) => {
            // The lead's first segment has its own colour, so a key can need two swatches.
            const swatches = new Map(
              bars.map(({ segments }) => [
                segments[position].color,
                segments[position],
              ])
            )
            return (
              <li key={key} className="flex items-center gap-2">
                <span className="flex">
                  {[...swatches.values()].map(({ color, isFaint }) => (
                    <span
                      key={color}
                      className={cn("w-3 bg-line", SWATCH_HEIGHT[position])}
                    >
                      <span
                        className={cn(
                          "block size-full",
                          isFaint && "opacity-70"
                        )}
                        style={{ backgroundColor: color }}
                      />
                    </span>
                  ))}
                </span>
                {name}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

function SegmentBar({
  segment,
  size,
  share,
  isGreyed,
}: {
  segment: Segment
  size: (typeof BAR_SIZE)[number]
  share: number
  isGreyed: boolean
}) {
  // An inline --fill would beat the kit's grey for a paused bar.
  const style: Record<string, string> = isGreyed
    ? {}
    : { "--fill": segment.color }
  // Fading the canvas fades its track too, so the element draws the track instead.
  if (segment.isFaint) {
    style["--track"] = "transparent"
    style.background = "var(--color-line)"
  }
  return (
    <Progress
      value={share}
      size={size}
      state={isGreyed ? "paused" : undefined}
      // A measure, not progress: the button or the row's label says what it shows.
      role="presentation"
      aria-hidden
      className={cn(
        "outline-offset-2 outline-ring group-focus-visible:outline-2",
        segment.isFaint && "[&>canvas]:opacity-70"
      )}
      style={style as CSSProperties}
    />
  )
}

/** Two segments, thick bar first. */
function segmentsOf(
  row: Consistency,
  show: "passes" | "failures",
  isLead: boolean
): Segment[] {
  if (show === "failures") {
    return [
      {
        key: "alwaysFail",
        name: "always fail",
        label: "always fail",
        tasks: row.alwaysFail,
        color: "var(--color-fail)",
      },
      {
        key: "sometimesFail",
        name: "sometimes fail",
        label: "sometimes fail",
        tasks: row.sometimesFail,
        color: "var(--color-fail)",
        isFaint: true,
      },
    ]
  }
  return [
    {
      key: "passEvery",
      name: "every repeat",
      label: "pass every repeat",
      tasks: row.passEvery,
      color: isLead ? "var(--color-accent)" : "var(--color-text)",
    },
    {
      key: "passSometimes",
      name: "only sometimes",
      label: "pass only sometimes",
      tasks: row.passSometimes,
      color: "var(--color-muted)",
    },
  ]
}
