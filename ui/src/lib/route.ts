import {
  type ComponentProps,
  createElement,
  type MouseEvent,
  useMemo,
  useSyncExternalStore,
} from "react"

import { type Filters, writeFilters } from "./filterQuery"
import { currentPlace } from "./returnPlace"

const SCREEN_BY_PATH = {
  // Overview and Failures became halves of Observations; their addresses, in saved links and
  // in links between cards, open it.
  "/": "observations",
  "/observations": "observations",
  "/failures": "observations",
  "/eval": "eval",
  "/eval/table": "eval-table",
  // Saved links: `/eval` shows the canvas now.
  "/eval/canvas": "eval-canvas",
  "/eval/blind-spots": "blind-spots",
  "/eval/proposals": "proposals",
  "/agents": "agents",
  "/experiments": "experiments",
  "/dashboards": "dashboards",
  "/settings": "settings",
} as const

export type ScreenPath = keyof typeof SCREEN_BY_PATH

export type Route =
  | { screen: (typeof SCREEN_BY_PATH)[ScreenPath] }
  | { screen: "trial"; task: string; configSlug: string; trialId: string }
  | { screen: "proposal"; id: string }
  | { screen: "request"; id: string }
  | { screen: "not-found" }

const NOT_FOUND: Route = { screen: "not-found" }

/** Every screen of an eval is under `/e/<name>`; the address without it is the home's. */
const EVAL_PREFIX = /^\/e\/([^/]+)/

/** The eval the address is in, or null on the home and on an address with no eval. */
export function evalIn(pathname: string): string | null {
  const named = pathname.match(EVAL_PREFIX)?.[1]
  if (named === undefined) return null
  try {
    return decodeURIComponent(named)
  } catch {
    // A stray % in a hand-edited address. The server has no eval of this name either.
    return named
  }
}

/** The screen's own part of an address, as `matchRoute` and `Link` take it. */
export function screenPathIn(pathname: string): string {
  return pathname.replace(EVAL_PREFIX, "") || "/"
}

export function evalPath(evalName: string, screenPath = "/"): string {
  const rest = screenPath === "/" ? "" : screenPath
  return `/e/${encodeURIComponent(evalName)}${rest}`
}

/** A screen's path inside the eval that `pathname` is in. A whole address is left as it is. */
export function inEval(path: string, pathname: string): string {
  const evalName = evalIn(pathname)
  if (evalName === null || EVAL_PREFIX.test(path)) return path
  return evalPath(evalName, path)
}

/** Filters name one eval's batches and configs, so only `fixtures=1` goes to another. */
function queryForAnotherEval(search: string): string {
  return new URLSearchParams(search).get("fixtures") === "1"
    ? "?fixtures=1"
    : ""
}

export function matchRoute(pathname: string): Route {
  const path = pathname.replace(/\/+$/, "") || "/"
  if (path in SCREEN_BY_PATH) {
    return { screen: SCREEN_BY_PATH[path as ScreenPath] }
  }
  // `/failures/trial/...` was a trial's address while it opened over Failures.
  const trial = path.match(
    /^(?:\/failures)?\/trial\/([^/]+)\/([^/]+)\/([^/]+)$/
  )
  const proposal = path.match(/^\/eval\/proposals\/([^/]+)$/)
  const request = path.match(/^\/eval\/proposals\/requests\/([^/]+)$/)
  try {
    if (proposal)
      return { screen: "proposal", id: decodeURIComponent(proposal[1]) }
    if (request)
      return { screen: "request", id: decodeURIComponent(request[1]) }
    if (!trial) return NOT_FOUND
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
  return `/trial/${segments.join("/")}`
}

export const proposalPath = (id: string) =>
  `/eval/proposals/${encodeURIComponent(id)}`

/** Under the proposals, and a segment deeper so that no proposal's id can be read as one. */
export const requestPath = (id: string) =>
  `/eval/proposals/requests/${encodeURIComponent(id)}`

/** Names the finding whose trials a trial's previous and next walk. */
const FINDING_PARAM = "finding"

export function findingIn(search: string): string | null {
  return new URLSearchParams(search).get(FINDING_PARAM)
}

/** The finding belongs to one visit of a trial, so it is carried only when given. */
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

type Destination = {
  filters?: Filters
  finding?: string
  /** `path` is the whole address of the home or of an eval, and no filter goes there. */
  leavesEval?: boolean
}

function addressOf(
  path: string,
  { pathname, search }: { pathname: string; search: string },
  { filters, finding, leavesEval }: Destination
): string {
  if (leavesEval) return path + queryForAnotherEval(search)
  return buildUrl(inEval(path, pathname), search, filters, finding)
}

/** The address the current history entry was opened from, null when none is known. */
export function openedFrom(): string | null {
  return (history.state?.from as string | undefined) ?? null
}

/**
 * Goes to `buildUrl` of the path, inside the current eval, and the current query. `replace`
 * changes the current history entry instead of adding one, and keeps what the entry knows.
 */
export function navigate(
  path: string,
  { replace = false, ...destination }: Destination & { replace?: boolean } = {}
) {
  goToAddress(addressOf(path, location, destination), { replace })
}

/** Goes to a whole address, with the query it has and nothing of the current one. */
export function goToAddress(url: string, { replace = false } = {}) {
  const isCurrent = url === location.pathname + location.search
  if (replace || isCurrent) history.replaceState(history.state, "", url)
  else {
    const from = location.pathname + location.search
    // The entry being left keeps its place, for the browser's Back to return to.
    history.replaceState({ ...history.state, place: currentPlace() }, "")
    history.pushState({ from }, "", url)
  }
  // The browser sends popstate for back and forward only.
  window.dispatchEvent(new PopStateEvent("popstate"))
}

export function usePathname(): string {
  return useSyncExternalStore(subscribe, () => location.pathname)
}

export function useRoute(): Route {
  const pathname = usePathname()
  return useMemo(() => matchRoute(screenPathIn(pathname)), [pathname])
}

export function useSearch(): string {
  return useSyncExternalStore(subscribe, () => location.search)
}

function subscribe(onChange: () => void) {
  window.addEventListener("popstate", onChange)
  return () => window.removeEventListener("popstate", onChange)
}

/**
 * An anchor to a screen of the current eval. It follows `buildUrl`: `to` is a path without a
 * query, the current query is kept, and `filters` changes the filters it names. With
 * `leavesEval`, `to` is the address of the home or of an eval.
 */
export function Link({
  to,
  filters,
  leavesEval,
  onClick,
  ...props
}: Omit<ComponentProps<"a">, "href"> & {
  to: string
  filters?: Filters
  leavesEval?: boolean
}) {
  const search = useSearch()
  const pathname = usePathname()

  function follow(event: MouseEvent<HTMLAnchorElement>) {
    onClick?.(event)
    const opensElsewhere =
      event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
    if (event.defaultPrevented || opensElsewhere) return
    event.preventDefault()
    navigate(to, { filters, leavesEval })
  }

  return createElement("a", {
    ...props,
    href: addressOf(to, { pathname, search }, { filters, leavesEval }),
    onClick: follow,
  })
}
