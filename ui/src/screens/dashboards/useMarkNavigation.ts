import { type FocusEvent, type KeyboardEvent, useState } from "react"

/**
 * Makes a chart with a mark for each trial one tab stop. Left and right go through a row's
 * marks, Home and End to its ends, up and down to the nearest mark of the next row that has any.
 *
 * Each row has `data-mark-row`, and each mark is a button inside an element with its id in
 * `data-mark-id`.
 */
export function useMarkNavigation(ids: string[]) {
  const [lastFocused, setLastFocused] = useState<string | null>(null)
  const tabStop =
    lastFocused !== null && ids.includes(lastFocused) ? lastFocused : ids[0]
  return {
    tabIndexOf: (id: string) => (id === tabStop ? 0 : -1),
    navigationProps: {
      onKeyDown: focusNextMark,
      onFocus: ({ target }: FocusEvent<HTMLElement>) => {
        const mark = target.closest<HTMLElement>("[data-mark-id]")
        if (mark) setLastFocused(mark.dataset.markId!)
      },
    },
  }
}

function focusNextMark(event: KeyboardEvent<HTMLElement>) {
  // With a modifier the key belongs to the browser: Alt and Left goes back.
  if (event.altKey || event.ctrlKey || event.metaKey) return
  const rows = [
    ...event.currentTarget.querySelectorAll<HTMLElement>("[data-mark-row]"),
  ]
    .map((row) => [
      ...row.querySelectorAll<HTMLElement>("[data-mark-id] button"),
    ])
    .filter((marks) => marks.length > 0)
  const current = event.target as HTMLElement
  const rowIndex = rows.findIndex((marks) => marks.includes(current))
  if (rowIndex === -1) return
  const row = rows[rowIndex]
  const next = {
    ArrowLeft: () => row[row.indexOf(current) - 1],
    ArrowRight: () => row[row.indexOf(current) + 1],
    ArrowUp: () => nearestTo(current, rows[rowIndex - 1]),
    ArrowDown: () => nearestTo(current, rows[rowIndex + 1]),
    Home: () => row[0],
    End: () => row.at(-1),
  }[event.key]
  if (!next) return
  // The arrow keys would also scroll the tile.
  event.preventDefault()
  next()?.focus()
}

function nearestTo(from: HTMLElement, marks: HTMLElement[] = []) {
  const left = (mark: HTMLElement) => mark.getBoundingClientRect().left
  const distance = (mark: HTMLElement) => Math.abs(left(mark) - left(from))
  return marks.toSorted((a, b) => distance(a) - distance(b)).at(0)
}
