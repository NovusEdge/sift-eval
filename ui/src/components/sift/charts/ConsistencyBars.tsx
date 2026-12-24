import type { Consistency } from "@/lib/data/consistency"
import { cn } from "@/lib/utils"

const HATCH =
  "bg-[repeating-linear-gradient(135deg,var(--color-fail)_0_2px,transparent_2px_6px)]"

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
  fill: string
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
      <ul className="-m-1 grid min-h-0 grid-cols-[minmax(0,auto)_minmax(50%,1fr)] gap-x-3 gap-y-3.5 overflow-y-auto p-1 text-sm @min-[400px]:grid-cols-[minmax(0,auto)_minmax(50%,1fr)_auto] @min-[800px]:grid-cols-[minmax(0,auto)_minmax(20%,1fr)_auto]">
        {bars.map(({ config, tasks, segments }) => {
          const label = segments
            .map((segment) => `${segment.tasks} ${segment.label}`)
            .join(", ")
          const isPicked = config === pickedConfig
          return (
            <li
              key={config}
              title={`${config}, ${tasks} tasks: ${label}`}
              className={cn(
                "col-span-full grid grid-cols-subgrid items-center transition-[opacity,filter] motion-reduce:transition-none",
                pickedConfig && !isPicked && "opacity-40 grayscale"
              )}
            >
              <span className="wrap-anywhere">{config}</span>
              <span
                // An image hides its content from a screen reader, buttons included.
                role={onSegmentClick ? "group" : "img"}
                aria-label={`${config}, ${tasks} tasks: ${label}`}
                className="flex h-3.5 bg-line"
              >
                {segments
                  .filter((segment) => segment.tasks > 0)
                  .map((segment) => {
                    const style = { width: `${(segment.tasks / tasks) * 100}%` }
                    if (!onSegmentClick) {
                      return (
                        <span
                          key={segment.key}
                          className={segment.fill}
                          style={style}
                        />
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
                          // The pseudo-element makes the 14px bar a 24px target.
                          "relative cursor-pointer outline-offset-2 outline-ring before:absolute before:inset-x-0 before:-inset-y-[5px] focus-visible:z-10 focus-visible:outline-2",
                          segment.fill
                        )}
                        style={style}
                      />
                    )
                  })}
              </span>
              {/* The bar's label says the same. A tile under 400px has no room for it. */}
              <span
                aria-hidden
                className="hidden text-right text-xs whitespace-nowrap text-muted @min-[400px]:block"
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
          const fills = new Set(
            bars.map(({ segments }) => segments[position].fill)
          )
          return (
            <li key={label} className="flex items-center gap-2">
              <span className="flex">
                {[...fills].map((fill) => (
                  <span key={fill} className={cn("size-3", fill)} />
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
        fill: "bg-fail",
      },
      {
        key: "sometimesFail",
        label: "sometimes fail",
        tasks: row.sometimesFail,
        fill: HATCH,
      },
    ]
  }
  return [
    {
      key: "passEvery",
      label: "pass every repeat",
      tasks: row.passEvery,
      fill: isLead ? "bg-primary" : "bg-text",
    },
    {
      key: "passSometimes",
      label: "pass only sometimes",
      // `passAtLeastOnce` includes the tasks of the first segment.
      tasks: row.passAtLeastOnce - row.passEvery,
      fill: "bg-muted-foreground",
    },
  ]
}
