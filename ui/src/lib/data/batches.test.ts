import { describe, expect, it } from "vitest"

import { changeAgainstPrevious, groupByBatch, previousBatch } from "./batches"
import { testTrial } from "./testTrial"

const old = { batch_id: null, started_at: "2026-11-01T00:00:00Z" }
const first = { batch_id: "z-first", started_at: "2026-12-01T00:00:00Z" }
const second = { batch_id: "a-second", started_at: "2026-12-02T00:00:00Z" }
const third = { batch_id: "m-third", started_at: "2026-12-03T00:00:00Z" }

// Newest first, as the server lists them. The second batch ran only "fast", and the
// first batch was still running when the third one started.
const batches = groupByBatch([
  testTrial({ ...first, started_at: "2026-12-04T00:00:00Z", verdict: "pass" }),
  testTrial({ ...third, verdict: "pass" }),
  testTrial({ ...third, config_slug: "fast" }),
  testTrial({ ...second, config_slug: "fast" }),
  testTrial({ ...first, verdict: "fail" }),
  testTrial(old),
  testTrial(old),
])

describe("groupByBatch", () => {
  it("orders batches by their first trial and collects trials without one", () => {
    expect(batches.map((b) => [b.id, b.trials.length])).toEqual([
      ["untracked", 2],
      ["z-first", 2],
      ["a-second", 1],
      ["m-third", 2],
    ])
  })

  it("orders batches that started in the same second the same way every time", () => {
    const trials = ["b", "a"].map((batch_id) => testTrial({ batch_id }))
    const ids = (list: typeof trials) => groupByBatch(list).map((b) => b.id)
    expect(ids(trials)).toEqual(["a", "b"])
    expect(ids(trials.reverse())).toEqual(["a", "b"])
  })
})

describe("previousBatch", () => {
  it("skips a batch that did not run the config", () => {
    expect(previousBatch(batches, "m-third", "default")?.id).toBe("z-first")
    expect(previousBatch(batches, "m-third", "fast")?.id).toBe("a-second")
  })

  it("has none before the first batch, since untracked trials are not a batch", () => {
    expect(previousBatch(batches, "z-first", "default")).toBeNull()
    expect(previousBatch(batches, "untracked", "default")).toBeNull()
    expect(previousBatch(batches, "no-such-batch", "default")).toBeNull()
  })
})

describe("changeAgainstPrevious", () => {
  it("compares the config's own pass rates", () => {
    expect(changeAgainstPrevious(batches, "m-third", "default")).toEqual({
      rate: 1,
      previousRate: 0.5,
      change: 0.5,
      previousBatchId: "z-first",
    })
  })

  it("is null without a previous batch", () => {
    expect(changeAgainstPrevious(batches, "z-first", "default")).toBeNull()
  })
})
