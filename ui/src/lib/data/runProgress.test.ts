import { describe, expect, it } from "vitest"

import type { BatchProgress } from "@/lib/api"

import {
  addDismissed,
  finishedText,
  lastHeard,
  parseDismissed,
  progressLabel,
  runBars,
  runName,
  stoppedText,
  timeLeft,
  titlePrefix,
  trackShares,
} from "./runProgress"

const START = "2026-12-25T12:00:00Z"
const NOW = Date.parse("2026-12-25T12:06:00Z")

function batch(changes: Partial<BatchProgress> = {}): BatchProgress {
  return {
    batch_id: "20261225T120000Z-cb3a61",
    name: "nightly",
    state: "running",
    planned: 40,
    started: 20,
    finished: 18,
    started_at: START,
    heartbeat_at: "2026-12-25T12:05:50Z",
    ended_at: null,
    jobs: 2,
    grader: null,
    cells: [],
    in_flight: [],
    ...changes,
  }
}

const nothing = {
  now: NOW,
  dismissed: new Set<string>(),
  justFinished: new Set<string>(),
}
const ids = (batches: BatchProgress[]) => batches.map((each) => each.batch_id)

describe("runBars", () => {
  it("keeps the server's order and counts the running batches past three", () => {
    const five = ["e", "d", "c", "b", "a"].map((id) => batch({ batch_id: id }))
    const bars = runBars(five, nothing)
    expect(ids(bars.shown)).toEqual(["e", "d", "c"])
    expect(bars.moreRunning).toBe(2)
  })

  it("shows a finished batch only while the page holds it", () => {
    const done = [batch({ batch_id: "done", state: "finished" })]
    expect(runBars(done, nothing).shown).toEqual([])
    const held = { ...nothing, justFinished: new Set(["done"]) }
    expect(ids(runBars(done, held).shown)).toEqual(["done"])
  })

  it("drops a stopped batch after 24 hours of silence, or when dismissed", () => {
    const stopped = [
      batch({
        batch_id: "fresh",
        state: "stopped",
        heartbeat_at: "2026-12-24T12:06:01Z",
      }),
      batch({
        batch_id: "old",
        state: "stopped",
        heartbeat_at: "2026-12-24T12:06:00Z",
      }),
    ]
    expect(ids(runBars(stopped, nothing).shown)).toEqual(["fresh"])
    const dismissed = { ...nothing, dismissed: new Set(["fresh"]) }
    expect(runBars(stopped, dismissed).shown).toEqual([])
  })
})

it("splits the track into finished and in flight", () => {
  expect(trackShares(batch())).toEqual({ finished: 45, inFlight: 5 })
  expect(trackShares(batch({ state: "stopped" })).inFlight).toBe(0)
  expect(trackShares(batch({ planned: 0 }))).toEqual({
    finished: 0,
    inFlight: 0,
  })
})

describe("timeLeft", () => {
  it("scales the time per finished trial to the trials still to finish", () => {
    // 6 minutes for 18 trials, 22 to go.
    expect(timeLeft(batch(), NOW)).toBe("about 7m left")
    expect(timeLeft(batch({ finished: 39 }), NOW)).toBe("under 1m left")
    expect(timeLeft(batch({ planned: 400 }), NOW)).toBe("about 2h 7m left")
  })

  it("waits for three finished trials, or one for each job", () => {
    expect(timeLeft(batch({ finished: 2 }), NOW)).toBeNull()
    expect(timeLeft(batch({ finished: 3 }), NOW)).not.toBeNull()
    expect(timeLeft(batch({ finished: 7, jobs: 8 }), NOW)).toBeNull()
    expect(timeLeft(batch({ finished: 8, jobs: 8 }), NOW)).not.toBeNull()
    expect(timeLeft(batch({ finished: 40 }), NOW)).toBeNull()
  })
})

it("names an unnamed batch as the batch picker does", () => {
  expect(runName(batch({ name: null }))).toBe("Dec 25, 12:00 UTC · cb3a61")
  expect(progressLabel(batch())).toBe("Batch nightly: 18 of 40 trials finished")
})

it("says how a stopped and a finished batch ended", () => {
  expect(stoppedText(batch({ finished: 31, planned: 48 }))).toBe(
    "stopped at 31 of 48"
  )
  expect(lastHeard(batch(), NOW)).toBe("last heard just now")
  expect(lastHeard(batch(), NOW + 3 * 60 * 60_000)).toBe("last heard 3 h ago")
  const done = batch({ finished: 40, ended_at: "2026-12-25T12:12:03Z" })
  expect(finishedText(done)).toBe("finished · 40 of 40 · 12m 3s")
})

it("puts the running batches' count before the tab's title", () => {
  const two = [batch(), batch({ finished: 2, planned: 10 })]
  expect(titlePrefix(two)).toBe("(20/50) ")
  expect(titlePrefix([batch({ state: "stopped" })])).toBe("")
})

it("remembers dismissed batches and ignores a text it cannot read", () => {
  const text = addDismissed(addDismissed(null, "a"), "b")
  expect([...parseDismissed(text)]).toEqual(["a", "b"])
  expect(parseDismissed("{not json").size).toBe(0)
  expect(parseDismissed('{"a":1}').size).toBe(0)
})
