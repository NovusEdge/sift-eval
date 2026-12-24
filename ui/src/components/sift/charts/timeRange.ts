import type { TrialListItem } from "@/lib/api"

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

/**
 * The `from` filter that stands for a dialog's time range over these trials, or undefined at
 * "all". A `from` already set stays when it is the later one, since the trials start there.
 */
export function rangeStartDay(
  trials: readonly TrialListItem[],
  rangeId: TimeRangeId,
  from: string | undefined
): string | undefined {
  const start = rangeStartTime(trials, rangeId, (trial) => trial.started_at)
  if (start === null) return undefined
  const startDay = new Date(start).toISOString().slice(0, "YYYY-MM-DD".length)
  return from && from > startDay ? from : startDay
}

/**
 * The trials of a range over batch points: from the first point the range leaves. The range
 * counts back from the newest batch, which can be older than the newest trial.
 */
export function trialsFromFirstPoint(
  trials: TrialListItem[],
  rangeId: TimeRangeId,
  shownPoints: readonly { startedAt: string }[]
): TrialListItem[] {
  if (rangeId === "all") return trials
  const start = Date.parse(shownPoints[0]?.startedAt)
  return trials.filter((trial) => Date.parse(trial.started_at) >= start)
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
