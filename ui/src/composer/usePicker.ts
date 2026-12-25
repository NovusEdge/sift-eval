import { useEffect, useEffectEvent, useState } from "react"

import { pageOf, type Target, targetAt, targetBetween } from "./pickable"

/** What a control on the page would start to act on. `click` is taken apart from these. */
const SWALLOWED = [
  "pointerup",
  "mousedown",
  "mouseup",
  "dblclick",
  "auxclick",
  "contextmenu",
] as const

/** What lies over the page and closes with Escape before the picking ends. */
const ON_TOP =
  "[data-slot=popover-content], [role=dialog], [role=alertdialog], [role=menu], [role=listbox]"

/**
 * While it is on, a click on the page picks the thing under it instead of using it. Returns
 * the thing the pointer or the keyboard's focus is on. The sidebar and the bar work as always.
 */
export function usePicker({
  isOn,
  onPick,
  onStop,
}: {
  isOn: boolean
  onPick: (target: Target) => void
  onStop: () => void
}): Target | null {
  const [hovered, setHovered] = useState<Target | null>(null)
  const pick = useEffectEvent(onPick)
  const stop = useEffectEvent(onStop)

  useEffect(() => {
    if (!isOn) return
    const listening = new AbortController()
    let under: EventTarget | null = null
    let pressed: Element | null = null
    let dragged: Target | null = null

    /** On the window and in the capture phase, so that no control of the page hears it. */
    function listen<Name extends keyof WindowEventMap>(
      name: Name,
      hear: (event: WindowEventMap[Name]) => void
    ) {
      window.addEventListener(name, hear, {
        capture: true,
        signal: listening.signal,
      })
    }
    function swallow(event: Event) {
      if (!pageOf(event.target)) return false
      event.preventDefault()
      event.stopPropagation()
      return true
    }

    listen("pointermove", ({ target, buttons }) => {
      // The button can be let go over the bar, where no click ends the drag.
      if (buttons === 0) pressed = dragged = null
      if (target === under) return
      under = target
      if (!(target instanceof Element)) return setHovered(null)
      if (pressed) dragged = targetBetween(pressed, target)
      setHovered(dragged ?? targetAt(target))
    })
    listen("pointerdown", (event) => {
      dragged = null
      pressed = swallow(event) ? (event.target as Element) : null
    })
    for (const name of SWALLOWED) listen(name, swallow)
    // A drag from one line to another ends in a click too, on an element that holds both.
    listen("click", (event) => {
      if (!swallow(event)) return
      const target = dragged ?? targetAt(event.target as Element)
      pressed = dragged = null
      if (target) pick(target)
    })
    listen("focusin", ({ target }) => {
      if (target instanceof Element && target.matches(":focus-visible")) {
        setHovered(targetAt(target))
      }
    })
    listen("keydown", (event) => {
      if (event.key !== "Escape") return
      if (document.querySelector(ON_TOP)) return
      event.preventDefault()
      event.stopPropagation()
      stop()
    })
    return () => {
      listening.abort()
      setHovered(null)
    }
  }, [isOn])

  return hovered
}
