import { useMemo } from "react"

import { navigate, useSearch } from "./route"

const FILTER_NAMES = [
  "experiment",
  "batch",
  "agent",
  "config",
  "task",
  "from",
  "to",
] as const

export type FilterName = (typeof FILTER_NAMES)[number]

/**
 * A filter that is not set is absent. `agent` is the 12-character id, `config` a slug, and
 * `from` and `to` are UTC days as `YYYY-MM-DD`. The server does not know the two dates;
 * apply them with `filterByDates`.
 */
export type Filters = Partial<Record<FilterName, string>>

export function readFilters(search: string): Filters {
  const params = new URLSearchParams(search)
  const filters: Filters = {}
  for (const name of FILTER_NAMES) {
    const value = params.get(name)
    if (value) filters[name] = value
  }
  return filters
}

/** The query string with exactly these filters, and every other parameter as it was. */
export function writeFilters(search: string, filters: Filters): string {
  const params = new URLSearchParams(search)
  for (const name of FILTER_NAMES) {
    const value = filters[name]
    if (value) params.set(name, value)
    else params.delete(name)
  }
  const query = params.toString()
  return query && `?${query}`
}

/**
 * Changing a filter replaces the history entry, so Back leaves the screen instead of
 * undoing filters one at a time.
 */
export function useFilters() {
  const search = useSearch()
  const filters = useMemo(() => readFilters(search), [search])

  function replaceFilters(next: Filters) {
    navigate(location.pathname, {
      search: writeFilters(location.search, next),
      replace: true,
    })
  }

  return {
    filters,
    /** Changes the named filters and keeps the rest. An undefined value unsets one. */
    setFilters: (changes: Filters) =>
      replaceFilters({ ...readFilters(location.search), ...changes }),
    clearFilters: () => replaceFilters({}),
  }
}
