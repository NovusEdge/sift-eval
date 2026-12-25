import type { PagePick } from "@/lib/api"
import { SCREEN_SCROLLER } from "@/lib/returnPlace"

import { joinLines, textPick } from "./picks"

/** What a click would pick, and the elements it is drawn on. */
export type Target = {
  id: string
  pick: PagePick
  marks: string[]
  elements: Element[]
}

/** An attribute of the element whose picks can be joined by dragging from one to another. */
export const PICK_RANGE = "data-pick-range"

const MARK = "data-pick"
/** Longer text under the cursor is a whole section, and nobody points at one. */
const MOST_POINTED_AT = 400

const makers = new WeakMap<Element, () => PagePick>()

/**
 * The attributes that make an element a thing to pick. The pick is made only when it is
 * wanted, so a table of many cells costs nothing.
 */
export function pickable(id: string, make: () => PagePick) {
  return {
    [MARK]: id,
    ref: (element: Element | null) => {
      if (element) makers.set(element, make)
    },
  }
}

export const markSelector = (mark: string) => `[${MARK}="${CSS.escape(mark)}"]`

/** What can be picked from, or null for a node outside it, as in the sidebar and the bar. */
export const pageOf = (node: EventTarget | null): Element | null =>
  node instanceof Element ? node.closest(`[${SCREEN_SCROLLER}]`) : null

export function targetAt(element: Element): Target | null {
  const page = pageOf(element)
  return page && (thingAt(element) ?? textTarget(element, page))
}

/** A thing the page has data for, which bare text is not. */
export function thingAt(element: Element): Target | null {
  const marked = pageOf(element) && element.closest(`[${MARK}]`)
  return marked ? markedTarget([marked]) : null
}

/** The things from one element to another in the same range, or null where they share none. */
export function targetBetween(from: Element, to: Element): Target | null {
  const range = from.closest(`[${PICK_RANGE}]`)
  if (!range || !range.contains(to)) return null
  const all = [...range.querySelectorAll(`[${MARK}]`)]
  const ends = [from, to].map((end) => all.indexOf(end.closest(`[${MARK}]`)!))
  if (ends.includes(-1)) return null
  return markedTarget(all.slice(Math.min(...ends), Math.max(...ends) + 1))
}

function markedTarget(elements: Element[]): Target | null {
  const picks = elements.flatMap((element) => makers.get(element)?.() ?? [])
  if (picks.length === 0) return null
  const marks = elements.map((element) => element.getAttribute(MARK)!)
  return {
    id: marks.join(" "),
    pick: picks.length === 1 ? picks[0] : joinLines(picks),
    marks,
    elements,
  }
}

/** The nearest element that says something. */
function textTarget(element: Element, page: Element): Target | null {
  const screen = page.getAttribute("aria-label") ?? "this screen"
  for (
    let node: Element | null = element;
    node && node !== page;
    node = node.parentElement
  ) {
    // An SVG element has no `innerText`.
    const words =
      node instanceof HTMLElement ? node.innerText : node.textContent
    const text = (words ?? "").replace(/\s+/g, " ").trim()
    if (text.length > MOST_POINTED_AT) return null
    if (text) {
      return {
        id: `text:${screen}:${text}`,
        pick: textPick(text, screen),
        marks: [],
        elements: [node],
      }
    }
  }
  return null
}
