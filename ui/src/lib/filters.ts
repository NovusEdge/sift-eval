import { useMemo } from "react"

import { type Filters, NO_FILTERS, readFilters } from "./filterQuery"
import { navigate, useSearch } from "./route"

export type { FilterName, Filters } from "./filterQuery"

/**
 * Changing a filter replaces the history entry, so Back leaves the screen instead of
 * undoing filters one at a time.
 */
export function useFilters() {
  const search = useSearch()
  const filters = useMemo(() => readFilters(search), [search])

  /** Changes the named filters and keeps the rest. An undefined value unsets one. */
  function setFilters(changes: Filters) {
    navigate(location.pathname, { filters: changes, replace: true })
  }

  return { filters, setFilters, clearFilters: () => setFilters(NO_FILTERS) }
}
