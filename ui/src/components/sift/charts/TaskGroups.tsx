import { ChevronRight } from "lucide-react"
import { useState } from "react"

import { cn } from "@/lib/utils"

/**
 * One config's tasks by name, a column for each group. Closed at first: with a dozen configs
 * the names were a wall of text under bars that already give the counts.
 */
export function TaskGroups({
  config,
  groups,
  className,
}: {
  config: string
  groups: { name: string; tasks: string[] }[]
  className?: string
}) {
  const [isOpen, setIsOpen] = useState(false)
  // The bars draw every group but the last, so only its count is new here.
  const undrawn = groups.at(-1)
  return (
    <div className={cn("text-xs", className)}>
      <button
        type="button"
        aria-expanded={isOpen}
        aria-label={`Task names for ${config}`}
        onClick={() => setIsOpen(!isOpen)}
        className="flex cursor-pointer items-center gap-1 text-muted outline-ring hover:text-text focus-visible:outline-2"
      >
        <ChevronRight
          aria-hidden
          className={cn("size-3 transition-transform", isOpen && "rotate-90")}
        />
        {undrawn && `${undrawn.tasks.length} ${undrawn.name} · `}
        task names
      </button>
      {isOpen && (
        <dl className="mt-1 grid grid-cols-1 gap-x-4 gap-y-1 @min-[600px]:grid-cols-3">
          {groups.map(({ name, tasks }) => (
            <div key={name}>
              <dt className="text-muted">{name}</dt>
              <dd className="wrap-anywhere">{tasks.join(", ") || "none"}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  )
}
