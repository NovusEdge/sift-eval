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
 * When a range over these items starts, in epoch milliseconds, or null when it has no limit
 * or there are no items. The days count back from the newest item and not from today, so an
 * eval last run a month ago still has something to show. The start is a UTC midnight,
 * because a link's `from` filter holds only a day and must cover the same trials.
 */
export function rangeStartTime<T>(
  items: readonly T[],
  rangeId: TimeRangeId,
  /** The item's ISO start time: `started_at` of a trial, `startedAt` of a point. */
  startOf: (item: T) => string
): number | null {
  const days = TIME_RANGES.find(({ id }) => id === rangeId)?.days ?? null
  if (days === null || items.length === 0) return null
  const newest = items.reduce(
    (latest, item) => Math.max(latest, Date.parse(startOf(item))),
    -Infinity
  )
  return (Math.floor(newest / DAY_MS) - days) * DAY_MS
}

/** The items that start at `rangeStartTime` or later, in the order given. */
export function itemsInRange<T>(
  items: T[],
  rangeId: TimeRangeId,
  startOf: (item: T) => string
): T[] {
  const rangeStart = rangeStartTime(items, rangeId, startOf)
  if (rangeStart === null) return items
  return items.filter((item) => Date.parse(startOf(item)) >= rangeStart)
}
