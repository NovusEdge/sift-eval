import { describe, expect, it } from "vitest"

import { filterByDates, passRateSeries } from "./series"
import { testTrial } from "./testTrial"

describe("passRateSeries", () => {
  it("gives one point per batch, oldest first, with each config that has a rate", () => {
    const early = { batch_id: "b1", started_at: "2026-12-01T00:00:00Z" }
    const late = { batch_id: "b2", started_at: "2026-12-02T00:00:00Z" }
    const series = passRateSeries([
      testTrial({ ...late, verdict: "pass" }),
      testTrial({ ...late, config_slug: "fast", verdict: "error" }),
      testTrial({ ...early, verdict: "pass" }),
      testTrial({ ...early, verdict: "fail" }),
      testTrial({ ...early, config_slug: "fast", verdict: "fail" }),
    ])
    expect(series).toEqual([
      {
        batchId: "b1",
        startedAt: early.started_at,
        configs: {
          default: { rate: 0.5, trials: 2 },
          fast: { rate: 0, trials: 1 },
        },
      },
      {
        batchId: "b2",
        startedAt: late.started_at,
        configs: { default: { rate: 1, trials: 1 } },
      },
    ])
  })
})

describe("filterByDates", () => {
  const trials = [
    "2026-12-01T23:59:59Z",
    "2026-12-02T00:00:00Z",
    "2026-12-03T23:59:59Z",
    "2026-12-04T00:00:00Z",
  ].map((started_at) => testTrial({ started_at }))

  it("includes the whole of the first and last day", () => {
    const kept = filterByDates(trials, "2026-12-02", "2026-12-03")
    expect(kept).toEqual(trials.slice(1, 3))
  })

  it("leaves a side without a date open", () => {
    expect(filterByDates(trials, null, "2026-12-01")).toEqual([trials[0]])
    expect(filterByDates(trials, "2026-12-04", null)).toEqual([trials[3]])
  })

  it("keeps nothing for a day that does not exist, which the server refuses", () => {
    expect(filterByDates(trials, "2026-02-30", null)).toEqual([])
    expect(filterByDates(trials, null, "2026-12-32")).toEqual([])
    expect(filterByDates(trials, null, "someday")).toEqual([])
  })
})
