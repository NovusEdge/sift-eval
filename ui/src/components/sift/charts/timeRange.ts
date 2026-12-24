const DAY_MS = 24 * 60 * 60 * 1000

/** What a chart dialog's time range offers. Null days means no limit. */
export const TIME_RANGES = [
  { id: "7d", days: 7, label: "Last 7 days" },
  { id: "30d", days: 30, label: "Last 30 days" },
  { id: "90d", days: 90, label: "Last 90 days" },
  { id: "all", days: null, label: "All dates" },
] as const

export type TimeRangeId = (typeof TIME_RANGES)[number]["id"]

/**
 * The items inside a range, in the order given. The days count back from the newest item
 * and not from today, so an eval last run a month ago still has something to show.
 */
export function itemsInRange<T>(
  items: T[],
  rangeId: TimeRangeId,
  /** The item's ISO start time: `started_at` of a trial, `startedAt` of a point. */
  startOf: (item: T) => string
): T[] {
  const days = TIME_RANGES.find(({ id }) => id === rangeId)?.days ?? null
  if (days === null) return items
  const timeOf = (item: T) => Date.parse(startOf(item))
  const newest = items.reduce(
    (latest, item) => Math.max(latest, timeOf(item)),
    -Infinity
  )
  return items.filter((item) => timeOf(item) >= newest - days * DAY_MS)
}
