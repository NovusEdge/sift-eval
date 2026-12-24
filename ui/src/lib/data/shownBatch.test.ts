import { describe, expect, it } from "vitest"

import { readFilters } from "../filterQuery"
import { shownBatch } from "./shownBatch"
import { testTrial } from "./testTrial"

const trials = [
  testTrial({ batch_id: "old", started_at: "2026-12-01T10:00:00Z" }),
  testTrial({
    batch_id: "new",
    config_slug: "a",
    started_at: "2026-12-02T10:00:00Z",
  }),
  testTrial({ batch_id: null, started_at: "2026-12-03T10:00:00Z" }),
]

describe("shownBatch", () => {
  it("takes the newest batch when the address names none", () => {
    expect(shownBatch(trials, {}, false)).toEqual({
      batch: "new",
      isNewest: true,
    })
  })

  it("takes the newest batch the other filters let through", () => {
    expect(shownBatch(trials, { to: "2026-12-01" }, false).batch).toBe("old")
  })

  it("keeps the batch of the address", () => {
    expect(shownBatch(trials, { batch: "old" }, false)).toEqual({
      batch: "old",
      isNewest: false,
    })
  })

  it("shows every batch when asked, or when no trial has one", () => {
    expect(shownBatch(trials, {}, true).batch).toBeUndefined()
    expect(shownBatch(trials.slice(2), {}, false).batch).toBeUndefined()
  })

  it("is not a batch filter for any other screen", () => {
    expect(readFilters("?batch=all&task=t")).toEqual({ task: "t" })
  })
})
