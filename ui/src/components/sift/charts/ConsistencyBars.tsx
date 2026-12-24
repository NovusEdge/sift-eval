import type { Consistency } from "@/lib/data/consistency"
import { cn } from "@/lib/utils"

const HATCH =
  "bg-[repeating-linear-gradient(135deg,var(--color-fail)_0_2px,transparent_2px_6px)]"

type Segment = { label: string; tasks: number; fill: string }

/** How evenly each config's repeats of a task agree: on passing, or on failing. */
export function ConsistencyBars({
  rows,
  show,
  leadConfig,
}: {
  rows: Consistency[]
  show: "passes" | "failures"
  leadConfig?: string
}) {
  const legend =
    show === "passes"
      ? [
          { label: "every repeat", fill: "bg-text" },
          { label: "at least once", fill: "bg-muted-foreground" },
        ]
      : [
          { label: "always fails", fill: "bg-fail" },
          { label: "sometimes", fill: HATCH },
        ]

  return (
    <div className="flex h-full flex-col justify-between gap-4 font-mono">
      <ul className="grid grid-cols-[minmax(0,auto)_minmax(50%,1fr)] gap-x-3 gap-y-3.5 text-sm">
        {rows.map((row) => {
          const segments = segmentsOf(row, show, row.config === leadConfig)
          const label = segments
            .map((segment) => `${segment.tasks} ${segment.label}`)
            .join(", ")
          return (
            <li
              key={row.config}
              title={`${row.config}, ${row.tasks} tasks: ${label}`}
              className="col-span-2 grid grid-cols-subgrid items-center"
            >
              <span className="truncate">{row.config}</span>
              <span
                role="img"
                aria-label={`${row.tasks} tasks: ${label}`}
                className="flex h-3.5 bg-line"
              >
                {segments.map(({ label, tasks, fill }) => (
                  <span
                    key={label}
                    className={fill}
                    style={{ width: `${(tasks / row.tasks) * 100}%` }}
                  />
                ))}
              </span>
            </li>
          )
        })}
      </ul>
      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
        {legend.map(({ label, fill }) => (
          <li key={label} className="flex items-center gap-2">
            <span className={cn("size-3", fill)} />
            {label}
          </li>
        ))}
      </ul>
    </div>
  )
}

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
