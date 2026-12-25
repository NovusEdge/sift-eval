import { useEffect, useRef } from "react"
import { createPortal } from "react-dom"

import { markSelector, type Target } from "./pickable"
import type { Chosen } from "./picks"

/** Outlines what is picked, on whatever the page draws it with now. */
export function PickedMarks({ picks }: { picks: readonly Chosen[] }) {
  const marks = picks.flatMap((chosen) => chosen.marks)
  if (marks.length === 0) return null
  const picked = `:is(${marks.map(markSelector).join(",")})`
  // The text of a list's row starts at its very edge, where a line would cross it.
  return (
    <style>{`${picked} {
      --picked: color-mix(in srgb, var(--color-accent) 16%, transparent);
      outline: 1px solid var(--color-accent);
      outline-offset: -1px;
      background-color: var(--picked);
    }
    li${picked} {
      border-radius: var(--radius-sm);
      outline-offset: ${LIST_ROW_GAP - 1}px;
      box-shadow: 0 0 0 ${LIST_ROW_GAP}px var(--picked);
    }`}</style>
  )
}

const LIST_ROW_GAP = 4

/** The frame around what a click would pick, with its name. */
export function PickOutline({ target }: { target: Target }) {
  const frame = useRef<HTMLDivElement>(null)

  // Follows the page through a scroll, a filter or a row that opens above it.
  useEffect(() => {
    let request = 0
    const gap = target.elements[0].matches("li") ? LIST_ROW_GAP : 0
    frame.current!.style.outlineOffset = `${gap}px`
    const { borderRadius } = getComputedStyle(target.elements[0])
    const isRounded = target.elements.length === 1 && borderRadius !== "0px"
    frame.current!.style.borderRadius = isRounded ? borderRadius : ""
    function place() {
      const boxes = target.elements
        .filter((element) => element.isConnected)
        .map((element) => element.getBoundingClientRect())
      const box = frame.current!
      box.hidden = boxes.length === 0
      if (boxes.length > 0) {
        const left = Math.min(...boxes.map((one) => one.left))
        const top = Math.min(...boxes.map((one) => one.top))
        const right = Math.max(...boxes.map((one) => one.right))
        const bottom = Math.max(...boxes.map((one) => one.bottom))
        box.style.transform = `translate(${left}px, ${top}px)`
        box.style.width = `${right - left}px`
        box.style.height = `${bottom - top}px`
        box.dataset.at = top < LABEL_HEIGHT ? "top" : ""
      }
      request = requestAnimationFrame(place)
    }
    place()
    return () => cancelAnimationFrame(request)
  }, [target])

  return createPortal(
    <div
      ref={frame}
      aria-hidden
      className="group pointer-events-none fixed top-0 left-0 z-30 rounded-sm outline outline-accent"
    >
      <span className="absolute bottom-full left-0 flex h-6 max-w-96 items-center rounded-t-md bg-primary px-2 text-xs font-medium whitespace-nowrap text-primary-foreground group-data-[at=top]:top-full group-data-[at=top]:bottom-auto">
        <span className="truncate">{labelOf(target)}</span>
      </span>
    </div>,
    document.body
  )
}

const LABEL_HEIGHT = 24

function labelOf({ pick: { kind, title, detail } }: Target): string {
  if (kind === "text") return "text"
  if (kind === "finding") return `finding · ${detail}`
  return `${title} · ${detail}`
}
