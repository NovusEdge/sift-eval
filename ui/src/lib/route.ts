import {
  type ComponentProps,
  createElement,
  type MouseEvent,
  useMemo,
  useSyncExternalStore,
} from "react"

const SCREEN_BY_PATH = {
  "/": "overview",
  "/failures": "failures",
  "/eval": "eval",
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

/**
 * Goes to a path, keeping the query string unless given another one. `replace` changes the
 * current history entry instead of adding one.
 */
export function navigate(
  path: string,
  {
    search = location.search,
    replace = false,
  }: { search?: string; replace?: boolean } = {}
) {
  const url = path + search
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

/** An anchor to a path in the app. It keeps the query string: the filters and `fixtures=1`. */
export function Link({
  to,
  onClick,
  ...props
}: Omit<ComponentProps<"a">, "href"> & { to: string }) {
  const search = useSearch()

  function follow(event: MouseEvent<HTMLAnchorElement>) {
    onClick?.(event)
    const opensElsewhere =
      event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
    if (event.defaultPrevented || opensElsewhere) return
    event.preventDefault()
    navigate(to)
  }

  return createElement("a", { ...props, href: to + search, onClick: follow })
}
