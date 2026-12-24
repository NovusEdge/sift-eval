import { useState } from "react"

import { cn } from "@/lib/utils"

/** Names shown of a long group. One name over still shows whole, so that no control hides a single name. */
const NAMES_SHOWN = 4

/** One config's tasks by name, a column for each group. Long groups open together. */
export function TaskGroups({
  config,
  groups,
  className,
}: {
  config: string
  groups: { name: string; tasks: string[] }[]
  className?: string
}) {
  const [showsAll, setShowsAll] = useState(false)
  const isLong = groups.some(({ tasks }) => tasks.length > NAMES_SHOWN + 1)
  return (
    <div className={cn("text-xs", className)}>
      <dl className="grid grid-cols-1 gap-x-4 gap-y-1 @min-[600px]:grid-cols-3">
        {groups.map(({ name, tasks }) => {
          const isCut = !showsAll && tasks.length > NAMES_SHOWN + 1
          const shown = isCut ? tasks.slice(0, NAMES_SHOWN) : tasks
          return (
            <div key={name} title={tasks.join(", ") || undefined}>
              <dt className="text-muted">
                {tasks.length} {name}
              </dt>
              <dd className="wrap-anywhere">
                {shown.join(", ")}
                {isCut && (
                  <span className="text-muted">
                    {" "}
                    +{tasks.length - NAMES_SHOWN} more
                  </span>
                )}
              </dd>
            </div>
          )
        })}
      </dl>
      {isLong && (
        <button
          type="button"
          aria-expanded={showsAll}
          aria-label={`${showsAll ? "Show fewer" : "Show all"} task names for ${config}`}
          onClick={() => setShowsAll(!showsAll)}
          className="mt-1 cursor-pointer text-muted underline outline-ring hover:text-text focus-visible:outline-2"
        >
          {showsAll ? "show fewer" : "show all names"}
        </button>
      )}
    </div>
  )
}
