import { LayoutGrid, List, Search } from "lucide-react"

import {
  InputGroup,
  InputGroupAddon,
  InputGroupInput,
} from "@/components/ui/input-group"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { FilterBar } from "@/shell/FilterBar"

import type { AgentsView } from "./useAgentsView"

export function AgentsToolbar({
  query,
  onQueryChange,
  view,
  onViewChange,
}: {
  query: string
  onQueryChange: (query: string) => void
  view: AgentsView
  onViewChange: (view: AgentsView) => void
}) {
  return (
    <div className="flex flex-wrap items-start gap-4">
      <InputGroup className="h-7 w-56">
        <InputGroupAddon>
          <Search aria-hidden />
        </InputGroupAddon>
        <InputGroupInput
          type="search"
          aria-label="Search agents"
          placeholder="Search agents"
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          className="text-xs md:text-xs"
        />
      </InputGroup>
      {/* Lets the filters wrap between the search and the switch, not push both off their row. */}
      <div className="min-w-80 flex-1">
        <FilterBar />
      </div>
      <ToggleGroup
        aria-label="View"
        variant="outline"
        size="sm"
        spacing={0}
        className="ml-auto"
        value={[view]}
        // Pressing the current option again gives an empty list.
        onValueChange={([next]) => next && onViewChange(next as AgentsView)}
      >
        <ToggleGroupItem value="grid" aria-label="Grid view" title="Grid view">
          <LayoutGrid aria-hidden />
        </ToggleGroupItem>
        <ToggleGroupItem value="list" aria-label="List view" title="List view">
          <List aria-hidden />
        </ToggleGroupItem>
      </ToggleGroup>
    </div>
  )
}
