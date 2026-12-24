import {
  type ComponentProps,
  createElement,
  type MouseEvent,
  useMemo,
  useSyncExternalStore,
} from "react"

import { type Filters, writeFilters } from "./filterQuery"

const SCREEN_BY_PATH = {
  "/": "overview",
  "/failures": "failures",
  "/eval": "eval",
  "/eval/blind-spots": "blind-spots",
  "/agents": "agents",
  "/experiments": "experiments",
  "/dashboards": "dashboards",
  "/settings": "settings",
} as const

export type ScreenPath = keyof typeof SCREEN_BY_PATH

export type Route =
  | { screen: (typeof SCREEN_BY_PATH)[ScreenPath] }
  | { screen: "trial"; task: string; configSlug: string; trialId: string }
  | { screen: "not-found" }

const NOT_FOUND: Route = { screen: "not-found" }

export function matchRoute(pathname: string): Route {
  const path = pathname.replace(/\/+$/, "") || "/"
  if (path in SCREEN_BY_PATH) {
    return { screen: SCREEN_BY_PATH[path as ScreenPath] }
  }
  const trial = path.match(/^\/failures\/trial\/([^/]+)\/([^/]+)\/([^/]+)$/)
  if (!trial) return NOT_FOUND
  try {
    const [task, configSlug, trialId] = trial.slice(1).map(decodeURIComponent)
    return { screen: "trial", task, configSlug, trialId }
  } catch {
    // decodeURIComponent throws on a stray % in a hand-edited address.
    return NOT_FOUND
  }
}

export function trialPath(
  task: string,
  configSlug: string,
  trialId: string
): string {
  const segments = [task, configSlug, trialId].map(encodeURIComponent)
  return `/failures/trial/${segments.join("/")}`
}

/** Names the finding whose trials the panel's previous and next walk. */
const FINDING_PARAM = "finding"

export function findingIn(search: string): string | null {
  return new URLSearchParams(search).get(FINDING_PARAM)
}

/** The finding belongs to one visit of the panel, so it is carried only when given. */
function withFinding(query: string, finding: string | undefined): string {
  if (!finding && !findingIn(query)) return query
  const params = new URLSearchParams(query)
  if (finding) params.set(FINDING_PARAM, finding)
  else params.delete(FINDING_PARAM)
  return params.size > 0 ? `?${params}` : ""
}

/**
 * The address of a path that carries the given query string along, with the named filters
 * changed. The path must not have a query of its own: filters go in `filters`, and every
 * other parameter, `fixtures=1` among them, is kept as it is. `finding` is the exception: the
 * address has the one passed here or none.
 */
export function buildUrl(
  path: string,
  search: string,
  filters?: Filters,
  finding?: string
): string {
  const query = filters ? writeFilters(search, filters) : search
  return path + withFinding(query, finding)
}

/**
 * Goes to `buildUrl` of the path and the current query. `replace` changes the current
 * history entry instead of adding one.
 */
export function navigate(
  path: string,
  {
    filters,
    finding,
    replace = false,
  }: { filters?: Filters; finding?: string; replace?: boolean } = {}
) {
  const url = buildUrl(path, location.search, filters, finding)
  const isCurrent = url === location.pathname + location.search
  if (replace || isCurrent) history.replaceState(null, "", url)
  else history.pushState(null, "", url)
  // The browser sends popstate for back and forward only.
  window.dispatchEvent(new PopStateEvent("popstate"))
}

export function useRoute(): Route {
  const pathname = useSyncExternalStore(subscribe, () => location.pathname)
  return useMemo(() => matchRoute(pathname), [pathname])
}

export function useSearch(): string {
  return useSyncExternalStore(subscribe, () => location.search)
}

function subscribe(onChange: () => void) {
  window.addEventListener("popstate", onChange)
  return () => window.removeEventListener("popstate", onChange)
}

/**
 * An anchor to a path in the app. It follows `buildUrl`: `to` is a path without a query, the
 * current query is kept, and `filters` changes the filters it names.
 */
export function Link({
  to,
  filters,
  onClick,
  ...props
}: Omit<ComponentProps<"a">, "href"> & { to: string; filters?: Filters }) {
  const search = useSearch()

  function follow(event: MouseEvent<HTMLAnchorElement>) {
    onClick?.(event)
    const opensElsewhere =
      event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
    if (event.defaultPrevented || opensElsewhere) return
    event.preventDefault()
    navigate(to, { filters })
  }

  return createElement("a", {
    ...props,
    href: buildUrl(to, search, filters),
    onClick: follow,
  })
}
