import { type RefObject, useEffect } from "react"

/**
 * Where a screen was when the person left it: how far it was scrolled, and which of its
 * controls had the focus. Kept on the history entry, so the browser's Back finds it.
 */
export type Place = { scroll: number; focus: number | null }

/** The attribute of the element a screen scrolls, which is not the window. */
export const SCREEN_SCROLLER = "data-screen-scroll"

const FOCUSABLE = "button, a[href], [tabindex='0']"
// A screen's charts and tables lay out after its data arrives, so one try is not enough.
const KEEP_TRYING_MS = 2000
const SETTLE_MS = 300

export function currentPlace(): Place | undefined {
  const screen = document.querySelector(`[${SCREEN_SCROLLER}]`)
  if (!screen) return undefined
  const controls = [...screen.querySelectorAll(FOCUSABLE)]
  const at = controls.indexOf(document.activeElement as Element)
  return { scroll: screen.scrollTop, focus: at < 0 ? null : at }
}

/** Puts a screen back where it was left, once `isReady` says its content is drawn. */
export function useReturnToPlace(
  ref: RefObject<HTMLElement | null>,
  isReady: boolean
) {
  useEffect(() => {
    const screen = ref.current
    const place = history.state?.place as Place | undefined
    if (!screen || !place || !isReady) return
    const started = performance.now()
    let frame = 0
    function forget() {
      history.replaceState({ ...history.state, place: undefined }, "")
    }
    function finish() {
      if (place!.focus !== null) {
        const control = screen!.querySelectorAll<HTMLElement>(FOCUSABLE)
        control[place!.focus]?.focus({ preventScroll: true })
      }
      stop()
      forget()
    }
    function attempt() {
      screen!.scrollTop = place!.scroll
      const elapsed = performance.now() - started
      const isThere = Math.abs(screen!.scrollTop - place!.scroll) < 2
      if ((isThere && elapsed > SETTLE_MS) || elapsed > KEEP_TRYING_MS) finish()
      else frame = requestAnimationFrame(attempt)
    }
    // The person's own scrolling wins over the restore.
    function giveUp() {
      stop()
      forget()
    }
    const inputs = ["wheel", "pointerdown", "keydown"] as const
    function stop() {
      cancelAnimationFrame(frame)
      inputs.forEach((name) => window.removeEventListener(name, giveUp))
    }
    inputs.forEach((name) => window.addEventListener(name, giveUp))
    attempt()
    return stop
  }, [ref, isReady])
}
