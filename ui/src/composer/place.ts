import { shortBatchId } from "@/components/sift/format"
import { type FilterName, readFilters } from "@/lib/filterQuery"
import { matchRoute, type Route } from "@/lib/route"

/** Where a message was written: the screen by its name, and the filters set on it. */
export type Place = {
  screen: string
  /** Each as its name and value, such as "config codex-low". */
  filters: string[]
}

type Screen = Exclude<Route["screen"], "trial" | "not-found">

// An address keeps its filters on a screen that has no filter bar, where they change nothing.
const SCREENS: Record<Screen, { name: string; hasFilters: boolean }> = {
  overview: { name: "Overview", hasFilters: true },
  observations: { name: "Observations", hasFilters: true },
  dashboards: { name: "Dashboards", hasFilters: true },
  failures: { name: "Failures", hasFilters: true },
  eval: { name: "Checks & tasks", hasFilters: true },
  "eval-canvas": { name: "Checks & tasks", hasFilters: true },
  "blind-spots": { name: "Blind spots", hasFilters: true },
  experiments: { name: "Experiments", hasFilters: true },
  proposals: { name: "Threads", hasFilters: false },
  proposal: { name: "Proposal", hasFilters: false },
  request: { name: "Request", hasFilters: false },
  agents: { name: "Agents", hasFilters: false },
  settings: { name: "Settings", hasFilters: false },
}

const shownValue = (name: FilterName, value: string) =>
  name === "batch" ? shortBatchId(value) : value

/**
 * The place of a request's `page`, which is a screen's path inside the eval with its query.
 * Null for an address that is no screen, as on a request that was saved without one.
 */
export function placeOf(page: string): Place | null {
  const [path, query = ""] = page.split("?")
  const route = matchRoute(path)
  if (!path || route.screen === "not-found") return null
  if (route.screen === "trial") {
    return {
      screen: `Trial of ${route.task} · ${route.configSlug}`,
      filters: [],
    }
  }
  const { name, hasFilters } = SCREENS[route.screen]
  const filters = hasFilters ? Object.entries(readFilters(query)) : []
  return {
    screen: name,
    filters: filters.map(
      ([filter, value]) =>
        `${filter} ${shownValue(filter as FilterName, value)}`
    ),
  }
}

export const placeText = ({ screen, filters }: Place) =>
  [screen, ...filters].join(" · ")
