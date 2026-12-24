import { describe, expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"

import { itemsInRange, rangeStartDay, rangeStartTime } from "./timeRange"

describe("itemsInRange", () => {
  // Newest first, as the server lists trials.
  const starts = [
    "2024-02-27T00:00:00Z",
    "2024-02-20T00:00:00Z",
    "2024-01-01T00:00:00Z",
  ]
  const startOf = (start: string) => start

  it("counts back from the newest item, however old it is", () => {
    expect(itemsInRange(starts, "7d", startOf)).toEqual(starts.slice(0, 2))
  })

  it("finds the newest item in either order", () => {
    const oldestFirst = starts.toReversed()
    expect(itemsInRange(oldestFirst, "7d", startOf)).toEqual(
      oldestFirst.slice(1)
    )
  })

  it("keeps everything when there is no limit", () => {
    expect(itemsInRange(starts, "all", startOf)).toEqual(starts)
  })
})

describe("rangeStartTime", () => {
  it("starts at midnight UTC, so a link that holds only the day covers the same items", () => {
    const starts = [
      "2024-02-27T10:40:00Z",
      "2024-02-20T09:00:00Z",
      "2024-02-19T23:59:00Z",
    ]
    const startOf = (start: string) => start
    expect(rangeStartTime(starts, "7d", startOf)).toBe(Date.UTC(2024, 1, 20))
    expect(itemsInRange(starts, "7d", startOf)).toEqual(starts.slice(0, 2))
  })

  it("has no start when there is nothing to count back from", () => {
    expect(rangeStartTime([], "7d", (start: string) => start)).toBeNull()
  })
})

describe("rangeStartDay", () => {
  const trials = ["2026-12-01T08:00:00Z", "2026-12-21T10:40:00Z"].map(
    (started_at) => testTrial({ started_at })
  )

  it("counts back from the newest trial", () => {
    expect(rangeStartDay(trials, "7d", undefined)).toBe("2026-12-14")
    expect(rangeStartDay(trials, "all", "2026-12-01")).toBeUndefined()
  })

  it("does not reach behind a from date that is already set", () => {
    expect(rangeStartDay(trials, "7d", "2026-12-18")).toBe("2026-12-18")
    expect(rangeStartDay(trials, "7d", "2026-12-02")).toBe("2026-12-14")
  })
})
