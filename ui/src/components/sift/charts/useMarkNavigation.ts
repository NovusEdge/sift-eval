import { type FocusEvent, type KeyboardEvent, useState } from "react"

/** The id of the mark a key moves to, or null when the key moves nowhere. */
type NextMarkId = (id: string, key: string, chart: HTMLElement) => string | null

/**
 * Makes a chart of many marks one tab stop: Tab enters at the last focused mark, and the keys
 * that `nextId` knows move between them. Each mark takes the focus, with a `tabIndex` from
 * here, and is inside an element with its id in `data-mark-id`.
 */
export function useMarkNavigation(ids: string[], nextId: NextMarkId) {
  const [lastFocused, setLastFocused] = useState<string | null>(null)
  const tabStop =
    lastFocused !== null && ids.includes(lastFocused) ? lastFocused : ids[0]

  function focusNextMark(event: KeyboardEvent<HTMLElement>) {
    const { key, target, currentTarget } = event
    // With a modifier the key belongs to the browser: Alt and Left goes back.
    if (event.altKey || event.ctrlKey || event.metaKey) return
    const id = markIdOf(target)
    const next = id && nextId(id, key, currentTarget)
    if (!next) return
    // The arrow keys would also scroll the tile.
    event.preventDefault()
    currentTarget
      .querySelector<HTMLElement>(
        `[data-mark-id="${CSS.escape(next)}"] [tabindex]`
      )
      ?.focus()
  }

  return {
    tabIndexOf: (id: string) => (id === tabStop ? 0 : -1),
    navigationProps: {
      onKeyDown: focusNextMark,
      onFocus: ({ target }: FocusEvent<HTMLElement>) => {
        const id = markIdOf(target)
        if (id) setLastFocused(id)
      },
    },
  }
}

const markIdOf = (target: EventTarget) =>
  (target as Element).closest<HTMLElement>("[data-mark-id]")?.dataset.markId

/**
 * For marks placed by a value: left and right go through a row's marks, Home and End to its
 * ends, up and down to the nearest mark of the next row that has any. Each row has
 * `data-mark-row`.
 */
export const nextMarkByPosition: NextMarkId = (id, key, chart) => {
  const rows = [...chart.querySelectorAll("[data-mark-row]")]
    .map((row) => [...row.querySelectorAll<HTMLElement>("[data-mark-id]")])
    .filter((marks) => marks.length > 0)
  const rowIndex = rows.findIndex((marks) =>
    marks.some((mark) => mark.dataset.markId === id)
  )
  if (rowIndex === -1) return null
  const row = rows[rowIndex]
  const index = row.findIndex((mark) => mark.dataset.markId === id)
  const next = {
    ArrowLeft: () => row[index - 1],
    ArrowRight: () => row[index + 1],
    ArrowUp: () => nearestTo(row[index], rows[rowIndex - 1]),
    ArrowDown: () => nearestTo(row[index], rows[rowIndex + 1]),
    Home: () => row[0],
    End: () => row.at(-1),
  }[key]
  return next?.()?.dataset.markId ?? null
}

function nearestTo(from: HTMLElement, marks: HTMLElement[] = []) {
  const left = (mark: HTMLElement) => mark.getBoundingClientRect().left
  const distance = (mark: HTMLElement) => Math.abs(left(mark) - left(from))
  return marks.toSorted((a, b) => distance(a) - distance(b)).at(0)
}
