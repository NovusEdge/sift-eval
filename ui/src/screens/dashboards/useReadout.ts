import { type SyntheticEvent, useRef, useState } from "react"

/** A mark's box in px, from the top left of the box that `boxRef` is on. */
type ActiveMark = {
  key: string
  centreX: number
  top: number
  bottom: number
  boxWidth: number
  boxHeight: number
}

/**
 * Which mark of a chart the readout describes: the hovered one, else the focused one. As in
 * the shared charts, moving the focus wins over a pointer that rests on another mark.
 */
export function useReadout() {
  const boxRef = useRef<HTMLDivElement>(null)
  const [hovered, setHovered] = useState<ActiveMark | null>(null)
  const [focused, setFocused] = useState<ActiveMark | null>(null)

  function markAt(key: string, { currentTarget }: SyntheticEvent) {
    const box = boxRef.current?.getBoundingClientRect()
    if (!box) return null
    const mark = currentTarget.getBoundingClientRect()
    return {
      key,
      centreX: (mark.left + mark.right) / 2 - box.left,
      top: mark.top - box.top,
      bottom: mark.bottom - box.top,
      boxWidth: box.width,
      boxHeight: box.height,
    }
  }

  const readoutTarget = (key: string) => ({
    onPointerMove: (event: SyntheticEvent) => {
      if (hovered?.key !== key) setHovered(markAt(key, event))
    },
    onPointerLeave: () => setHovered(null),
    onFocus: (event: SyntheticEvent) => {
      setFocused(markAt(key, event))
      setHovered(null)
    },
    onBlur: () => setFocused(null),
  })

  return { boxRef, active: hovered ?? focused, readoutTarget }
}

/** Where a `Readout` goes: beside the mark, on the side of it with more room. */
export function readoutPlace(mark: ActiveMark) {
  const isInLowerHalf = mark.top + mark.bottom > mark.boxHeight
  return {
    x: mark.centreX,
    width: mark.boxWidth,
    vertical: isInLowerHalf
      ? { bottom: mark.boxHeight - mark.top + 4 }
      : { top: mark.bottom + 4 },
  }
}
