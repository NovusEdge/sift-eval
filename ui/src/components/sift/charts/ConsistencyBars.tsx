import type { CSSProperties } from "react"
import { Progress } from "@/components/fabricui/progress"
import type { Consistency } from "@/lib/data/consistency"
import { cn } from "@/lib/utils"

/** Bar thickness of the first and second segment, in the bar and in the legend. */
const BAR_SIZE = ["lg", "sm"] as const
const SWATCH_HEIGHT = ["h-2", "h-1"]

const LEGEND = {
  passes: ["every repeat", "at least once"],
  failures: ["always fails", "sometimes"],
}

/** Which of a config's tasks a segment stands for. No task is in both segments of a bar. */
export type ConsistencySegment =
  "passEvery" | "passSometimes" | "alwaysFail" | "sometimesFail"

type Segment = {
  key: ConsistencySegment
  /** Reads after "3 of 8 tasks". */
  label: string
  tasks: number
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
  show,
  leadConfig,
  pickedConfig,
  onSegmentClick,
}: {
  rows: Consistency[]
  show: "passes" | "failures"
  /** Drawn in the accent when `show` is "passes". */
  leadConfig?: string
  /** The config a filter shows alone. The other rows stay, greyed. */
  pickedConfig?: string
  onSegmentClick?: (config: string, segment: ConsistencySegment) => void
}) {
  if (rows.length === 0) return null
  const bars = rows.map((row) => ({
    ...row,
    segments: segmentsOf(row, show, row.config === leadConfig),
  }))

  return (
    <div className="@container flex h-full flex-col justify-between gap-4 font-mono">
      {/* The padding keeps a focused segment's outline inside the scrolling box. */}
      <ul
        className={cn(
          "-m-1 grid min-h-0 grid-cols-[minmax(0,auto)_minmax(50%,1fr)] gap-x-3 overflow-y-auto p-1 text-sm @min-[400px]:grid-cols-[minmax(0,auto)_minmax(50%,1fr)_auto] @min-[800px]:grid-cols-[minmax(0,auto)_minmax(20%,1fr)_auto]",
          // The 24px targets already space the clickable rows.
          !onSegmentClick && "gap-y-3.5"
        )}
      >
        {bars.map(({ config, tasks, segments }) => {
          const label = segments
            .map((segment) => `${segment.tasks} ${segment.label}`)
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
              title={`${config}, ${tasks} tasks: ${label}`}
              className="col-span-full grid grid-cols-subgrid items-center"
            >
              <span className={cn("wrap-anywhere", dimmed)}>{config}</span>
              <span
                // An image hides its content from a screen reader, buttons included.
                role={onSegmentClick ? "group" : "img"}
                aria-label={`${config}, ${tasks} tasks: ${label}`}
                className={cn("flex flex-col", !onSegmentClick && "gap-0.5")}
              >
                {segments.map((segment, position) => {
                  const bar = (
                    <SegmentBar
                      // The engine redraws on a new value or state, not on a new colour.
                      key={segment.color}
                      segment={segment}
                      size={BAR_SIZE[position]}
                      share={(segment.tasks / tasks) * 100}
                      isGreyed={isGreyed}
                    />
                  )
                  if (!onSegmentClick) {
                    return <span key={segment.key}>{bar}</span>
                  }
                  // Two 24px targets, with the bars at the edges where they meet.
                  const target = cn(
                    "flex h-6",
                    position === 0 ? "items-end pb-px" : "items-start pt-px"
                  )
                  if (segment.tasks === 0) {
                    return (
                      <span key={segment.key} className={target}>
                        {bar}
                      </span>
                    )
                  }
                  const action = `Show only ${config}: ${segment.tasks} of ${tasks} tasks ${segment.label}`
                  return (
                    <button
                      key={segment.key}
                      type="button"
                      title={isPicked ? "Show every config again" : action}
                      aria-label={action}
                      aria-pressed={isPicked}
                      onClick={() => onSegmentClick(config, segment.key)}
                      className={cn(
                        "group cursor-pointer outline-none",
                        target
                      )}
                    >
                      {bar}
                    </button>
                  )
                })}
              </span>
              {/* The bar's label says the same. A tile under 400px has no room for it. */}
              <span
                aria-hidden
                className={cn(
                  "hidden text-right text-xs whitespace-nowrap text-muted @min-[400px]:block",
                  dimmed
                )}
              >
                <span className="@min-[800px]:hidden">
                  {segments.map((segment) => segment.tasks).join(" + ")} of{" "}
                  {tasks}
                </span>
                <span className="hidden @min-[800px]:inline">
                  {label}, of {tasks} {tasks === 1 ? "task" : "tasks"}
                </span>
              </span>
            </li>
          )
        })}
      </ul>
      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
        {LEGEND[show].map((label, position) => {
          // The lead's first segment has its own colour, so a key can need two swatches.
          const swatches = new Map(
            bars.map(({ segments }) => [
              segments[position].color,
              segments[position],
            ])
          )
          return (
            <li key={label} className="flex items-center gap-2">
              <span className="flex">
                {[...swatches.values()].map(({ color, isFaint }) => (
                  <span
                    key={color}
                    className={cn("w-3 bg-line", SWATCH_HEIGHT[position])}
                  >
                    <span
                      className={cn("block size-full", isFaint && "opacity-70")}
                      style={{ backgroundColor: color }}
                    />
                  </span>
                ))}
              </span>
              {label}
            </li>
          )
        })}
      </ul>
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

/** Two segments, in the order of the legend. */
function segmentsOf(
  row: Consistency,
  show: "passes" | "failures",
  isLead: boolean
): Segment[] {
  if (show === "failures") {
    return [
      {
        key: "alwaysFail",
        label: "always fail",
        tasks: row.alwaysFail,
        color: "var(--color-fail)",
      },
      {
        key: "sometimesFail",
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
      label: "pass every repeat",
      tasks: row.passEvery,
      color: isLead ? "var(--color-accent)" : "var(--color-text)",
    },
    {
      key: "passSometimes",
      label: "pass only sometimes",
      // `passAtLeastOnce` includes the tasks of the first segment.
      tasks: row.passAtLeastOnce - row.passEvery,
      color: "var(--color-muted)",
    },
  ]
}
