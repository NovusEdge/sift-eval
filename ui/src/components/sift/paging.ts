import { useState } from "react"

import { announceStoredText, textStore, useStoredText } from "@/lib/settings"

/** The rows of page `page`, counted from 1. A page past the end becomes the last one. */
export function pageBounds(total: number, page: number, size: number) {
  const pageCount = Math.max(1, Math.ceil(total / size))
  const current = Math.min(Math.max(page, 1), pageCount)
  const start = (current - 1) * size
  return {
    page: current,
    pageCount,
    start,
    end: Math.min(start + size, total),
  }
}

export function positionText(
  start: number,
  end: number,
  total: number,
  /** What is counted, where the word helps: "batches". */
  unit?: string
): string {
  const from = end - start > 1 ? `${start + 1} to ` : ""
  const position = total === 0 ? "0 of 0" : `${from}${end} of ${total}`
  return unit ? `${position} ${unit}` : position
}

export function tickedText(
  ticked: readonly string[],
  onPage: ReadonlySet<string>
): string {
  const elsewhere = ticked.filter((each) => !onPage.has(each)).length
  const count = `${ticked.length} ticked`
  if (elsewhere === 0) return count
  return `${count}, ${elsewhere} on other pages`
}

const SIZES = [10, 25, 50]
// The cards go two, three, four or six to a row, and each of these fills every one.
const CARD_SIZES = [12, 24, 48]

// Their own keys: `Settings` holds what the Settings screen offers, and these are not there.
const table = (key: string, sizes = SIZES, initial = sizes[0]) => ({
  sizes,
  initial,
  store: textStore(key, () => localStorage),
})

const TABLES = {
  agentsList: table("sift.agents.pageSize"),
  agentsGrid: table("sift.agents.gridPageSize", CARD_SIZES),
  blindSpots: table("sift.blindSpots.pageSize", SIZES, 25),
  configs: table("sift.configs.pageSize"),
  evalTasks: table("sift.eval.tasksPageSize", SIZES, 25),
  experiments: table("sift.experiments.pageSize"),
}

/** A change of `resetKey` returns to page 1. */
export function usePaged<Row>(
  rows: readonly Row[],
  name: keyof typeof TABLES,
  resetKey = ""
) {
  const { sizes, initial, store } = TABLES[name]
  const saved = Number(useStoredText(store))
  const size = sizes.includes(saved) ? saved : initial
  const [wanted, setWanted] = useState({ page: 1, resetKey })
  if (wanted.resetKey !== resetKey) setWanted({ page: 1, resetKey })
  const bounds = pageBounds(rows.length, wanted.page, size)

  return {
    ...bounds,
    size,
    sizes,
    total: rows.length,
    rows: rows.slice(bounds.start, bounds.end),
    goTo: (page: number) => setWanted({ page, resetKey }),
    resize(next: number) {
      store.write(String(next))
      announceStoredText()
      setWanted({ page: 1, resetKey })
    },
  }
}
