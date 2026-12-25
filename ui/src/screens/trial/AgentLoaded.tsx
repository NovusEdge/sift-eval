import { Collapsible } from "@base-ui/react/collapsible"
import { ChevronRight } from "lucide-react"
import { useState } from "react"

import {
  cappedNames,
  type Loaded,
  LOADED_LISTS,
  loadedCounts,
} from "./agentLoaded"

/** What the agent had loaded, as counts that open the names. */
export function AgentLoaded({ loaded }: { loaded: Loaded }) {
  const counts = loadedCounts(loaded)
  // Wraps between counts only, so no number is parted from what it counts.
  const summary = (
    <span>
      {counts.map((count, index) => (
        <span key={count}>
          <span className="whitespace-nowrap">
            {count}
            {index < counts.length - 1 && " ·"}
          </span>{" "}
        </span>
      ))}
    </span>
  )
  const lists = LOADED_LISTS.filter(([key]) => loaded[key]?.length)
  if (lists.length === 0) return summary
  return (
    <Collapsible.Root>
      <Collapsible.Trigger className="group flex cursor-pointer items-start gap-1 rounded-sm text-left outline-ring focus-visible:outline-2">
        <ChevronRight
          aria-hidden
          className="mt-0.5 size-3.5 shrink-0 text-muted group-data-panel-open:rotate-90"
        />
        {summary}
      </Collapsible.Trigger>
      <Collapsible.Panel className="flex flex-col gap-2 pt-2 text-xs">
        {lists.map(([key, , label]) => (
          <Names key={key} label={label} names={loaded[key] ?? []} />
        ))}
      </Collapsible.Panel>
    </Collapsible.Root>
  )
}

function Names({ label, names }: { label: string; names: string[] }) {
  const [isAll, setIsAll] = useState(false)
  const { shown, hidden } = cappedNames(names)
  return (
    <div>
      <span className="text-muted">
        {label} {names.length}
      </span>
      <p className="wrap-anywhere">{(isAll ? names : shown).join(" · ")}</p>
      {hidden > 0 && (
        <button
          type="button"
          aria-expanded={isAll}
          onClick={() => setIsAll(!isAll)}
          className="cursor-pointer rounded-sm text-muted underline outline-ring hover:text-text focus-visible:outline-2"
        >
          {isAll ? "fewer" : `${hidden} more`}
        </button>
      )}
    </div>
  )
}
