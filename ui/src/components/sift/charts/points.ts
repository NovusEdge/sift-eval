import type { SeriesPoint } from "@/lib/data/series"

import { formatDay } from "../format"

/**
 * When each batch started, no longer than it takes to tell them apart: "Dec 24", with the
 * time where another batch started that day, and with seconds where one started that minute.
 */
export function startLabels(
  points: readonly Pick<SeriesPoint, "startedAt">[]
): string[] {
  const sharedUpTo = (startedAt: string, length: number) =>
    points.filter((point) =>
      point.startedAt.startsWith(startedAt.slice(0, length))
    ).length > 1
  return points.map(({ startedAt }) => {
    const day = formatDay(startedAt)
    if (!sharedUpTo(startedAt, "YYYY-MM-DD".length)) return day
    const minute = "YYYY-MM-DDTHH:MM".length
    const end = sharedUpTo(startedAt, minute) ? minute + ":SS".length : minute
    return `${day}, ${startedAt.slice("YYYY-MM-DDT".length, end)} UTC`
  })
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

/** One config's point in one batch; `index` is the batch's place in the points. */
export type PointPosition = { config: string; index: number }

/** The batch closest to `index` that the config has a value in, or null when it has none. */
export function nearestPoint(
  points: SeriesPoint[],
  config: string,
  index: number
): PointPosition | null {
  for (let distance = 0; distance < points.length; distance++) {
    for (const candidate of [index - distance, index + distance]) {
      if (points[candidate]?.configs[config]) {
        return { config, index: candidate }
      }
    }
  }
  return null
}

/**
 * The point an arrow key leads to: left and right along the config's line, up and down
 * through `configs` in their order. Null at an edge and for any other key.
 */
export function pointAfterKey(
  points: SeriesPoint[],
  configs: string[],
  from: PointPosition,
  key: string
): PointPosition | null {
  if (key === "ArrowLeft" || key === "ArrowRight") {
    const step = key === "ArrowLeft" ? -1 : 1
    for (let i = from.index + step; i >= 0 && i < points.length; i += step) {
      if (points[i].configs[from.config]) return { ...from, index: i }
    }
  }
  if (key === "ArrowUp" || key === "ArrowDown") {
    const step = key === "ArrowUp" ? -1 : 1
    const start = configs.indexOf(from.config) + step
    for (let i = start; i >= 0 && i < configs.length; i += step) {
      const nearest = nearestPoint(points, configs[i], from.index)
      if (nearest) return nearest
    }
  }
  return null
}
