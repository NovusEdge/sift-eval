import type { Consistency } from "@/lib/data/consistency"
import { cn } from "@/lib/utils"

const HATCH =
  "bg-[repeating-linear-gradient(135deg,var(--color-fail)_0_2px,transparent_2px_6px)]"

const LEGEND = {
  passes: ["every repeat", "at least once"],
  failures: ["always fails", "sometimes"],
}

type Segment = { label: string; tasks: number; fill: string }

/** How evenly each config's repeats of a task agree: on passing, or on failing. */
export function ConsistencyBars({
  rows,
  show,
  leadConfig,
}: {
  rows: Consistency[]
  show: "passes" | "failures"
  /** Drawn in the accent when `show` is "passes". */
  leadConfig?: string
}) {
  const bars = rows.map((row) => ({
    ...row,
    segments: segmentsOf(row, show, row.config === leadConfig),
  }))

  return (
    <div className="flex h-full flex-col justify-between gap-4 font-mono">
      <ul className="grid min-h-0 grid-cols-[minmax(0,auto)_minmax(50%,1fr)] gap-x-3 gap-y-3.5 overflow-y-auto text-sm">
        {bars.map(({ config, tasks, segments }) => {
          const label = segments
            .map((segment) => `${segment.tasks} ${segment.label}`)
            .join(", ")
          return (
            <li
              key={config}
              title={`${config}, ${tasks} tasks: ${label}`}
              className="col-span-2 grid grid-cols-subgrid items-center"
            >
              <span className="truncate">{config}</span>
              <span
                role="img"
                aria-label={`${tasks} tasks: ${label}`}
                className="flex h-3.5 bg-line"
              >
                {segments.map((segment) => (
                  <span
                    key={segment.label}
                    className={segment.fill}
                    style={{ width: `${(segment.tasks / tasks) * 100}%` }}
                  />
                ))}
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
      { label: "always fail", tasks: row.alwaysFail, fill: "bg-fail" },
      { label: "sometimes fail", tasks: row.sometimesFail, fill: HATCH },
    ]
  }
  return [
    {
      label: "pass every repeat",
      tasks: row.passEvery,
      fill: isLead ? "bg-primary" : "bg-text",
    },
    {
      label: "pass only sometimes",
      // `passAtLeastOnce` includes the tasks of the first segment.
      tasks: row.passAtLeastOnce - row.passEvery,
      fill: "bg-muted-foreground",
    },
  ]
}
