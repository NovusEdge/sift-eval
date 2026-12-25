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

const none = new Set<string>()

describe("shownBatch", () => {
  it("takes the newest batch when the address names none", () => {
    expect(shownBatch(trials, {}, false, none)).toEqual({
      batch: "new",
      isNewest: true,
      skipsRunning: false,
    })
  })

  it("takes the newest batch the other filters let through", () => {
    const shown = shownBatch(trials, { to: "2026-12-01" }, false, none)
    expect(shown.batch).toBe("old")
  })

  it("stays on the newest finished batch while one runs, and says so", () => {
    expect(shownBatch(trials, {}, false, new Set(["new"]))).toMatchObject({
      batch: "old",
      skipsRunning: true,
    })
  })

  it("uses a running batch when there is no other", () => {
    const running = new Set(["new", "old"])
    expect(shownBatch(trials, {}, false, running)).toMatchObject({
      batch: "new",
      skipsRunning: false,
    })
  })

  it("keeps the batch of the address, running or not", () => {
    const shown = shownBatch(trials, { batch: "new" }, false, new Set(["new"]))
    expect(shown).toEqual({
      batch: "new",
      isNewest: false,
      skipsRunning: false,
    })
  })

  it("shows every batch when asked, or when no trial has one", () => {
    expect(shownBatch(trials, {}, true, none).batch).toBeUndefined()
    expect(shownBatch(trials.slice(2), {}, false, none).batch).toBeUndefined()
  })

  it("is not a batch filter for any other screen", () => {
    expect(readFilters("?batch=all&task=t")).toEqual({ task: "t" })
  })
})
