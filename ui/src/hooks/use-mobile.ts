import * as React from "react"

const MOBILE_BREAKPOINT = 768

const mobileQuery = window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT - 1}px)`)

function subscribe(onChange: () => void) {
  mobileQuery.addEventListener("change", onChange)
  return () => mobileQuery.removeEventListener("change", onChange)
}

export function useIsMobile() {
  return React.useSyncExternalStore(subscribe, () => mobileQuery.matches)
}
