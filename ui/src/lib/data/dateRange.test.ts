import { expect, it } from "vitest"

import { startTimeRange } from "./dateRange"

it("covers both days in full: from its start, to the start of the day after", () => {
  expect(startTimeRange("2026-12-02", "2026-12-02")).toEqual({
    since: "2026-12-02T00:00:00Z",
    until: "2026-12-03T00:00:00Z",
  })
})

it("rolls the last day over the end of a month, a leap day and a year", () => {
  const until = (to: string) => startTimeRange(undefined, to).until
  expect(until("2026-11-30")).toBe("2026-12-01T00:00:00Z")
  expect(until("2028-02-28")).toBe("2028-02-29T00:00:00Z")
  expect(until("2026-12-31")).toBe("2027-01-01T00:00:00Z")
})

it("leaves out a side without a day", () => {
  expect(startTimeRange("2026-12-02", undefined)).toEqual({
    since: "2026-12-02T00:00:00Z",
  })
  expect(startTimeRange(undefined, undefined)).toEqual({})
})

it.each(["someday", "2026-02-30", "2026-13-01"])(
  "hands on %s as it is, so the server's error names it",
  (day) => {
    expect(startTimeRange(day, day)).toEqual({ since: day, until: day })
  }
)
