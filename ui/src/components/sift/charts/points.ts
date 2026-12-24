import type { SeriesPoint } from "@/lib/data/series"

const DAY_MS = 24 * 60 * 60 * 1000

/**
 * The points of the last `days` days, counted back from the newest point and not from
 * today, so an eval last run a month ago still has something to show. Null keeps all.
 * Takes and returns points oldest first.
 */
export function pointsInRange(
  points: SeriesPoint[],
  days: number | null
): SeriesPoint[] {
  const newest = points.at(-1)
  if (!newest || days === null) return points
  const oldestAllowed = Date.parse(newest.startedAt) - days * DAY_MS
  return points.filter((point) => Date.parse(point.startedAt) >= oldestAllowed)
}

/**
 * Fills each run of nulls between two known values with a straight line. Nulls before the
 * first known value and after the last one stay.
 */
export function bridgeGaps(values: (number | null)[]): (number | null)[] {
  const bridged = [...values]
  let lastKnown: { index: number; value: number } | null = null
  for (const [index, value] of values.entries()) {
    if (value === null) continue
    if (lastKnown) {
      const step = (value - lastKnown.value) / (index - lastKnown.index)
      for (let gap = lastKnown.index + 1; gap < index; gap++) {
        bridged[gap] = lastKnown.value + step * (gap - lastKnown.index)
      }
    }
    lastKnown = { index, value }
  }
  return bridged
}
