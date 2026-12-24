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
 * A filter that is not set is absent. `agent` is the 12-character id, `config` one exact slug,
 * which the API client sends as `config_slug`, and `from` and `to` are UTC days as
 * `YYYY-MM-DD`. The server takes times, as `since` and `until`; `startTimeRange` turns the two
 * days into them.
 */
export type Filters = Partial<Record<FilterName, string>>

/**
 * The `batch` of an address that asks Overview for every batch, where no `batch` at all means
 * the newest one. No screen filters by it, so `readFilters` leaves it out.
 */
export const ALL_BATCHES = "all"

export const asksForAllBatches = (search: string) =>
  new URLSearchParams(search).get("batch") === ALL_BATCHES

/** Passed as changes, this unsets every filter. */
export const NO_FILTERS: Filters = Object.fromEntries(
  FILTER_NAMES.map((name) => [name, undefined])
)

export function readFilters(search: string): Filters {
  const params = new URLSearchParams(search)
  const filters: Filters = {}
  for (const name of FILTER_NAMES) {
    const value = params.get(name)
    const isEveryBatch = name === "batch" && value === ALL_BATCHES
    if (value && !isEveryBatch) filters[name] = value
  }
  return filters
}

/**
 * The query string with the named filters changed: undefined unsets one. Filters that are not
 * named, and parameters that are not filters, stay as they were.
 */
export function writeFilters(search: string, changes: Filters): string {
  const params = new URLSearchParams(search)
  for (const name of FILTER_NAMES) {
    if (!(name in changes)) continue
    const value = changes[name]
    if (value) params.set(name, value)
    else params.delete(name)
  }
  const query = params.toString()
  return query && `?${query}`
}
