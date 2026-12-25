import { describe, expect, it } from "vitest"

import type { BatchProgress } from "@/lib/api"

import { groupByBatch, previousBatch } from "./batches"
import {
  addDismissed,
  finishedPoints,
  finishedText,
  finishedTrials,
  lastHeard,
  newestFinished,
  parseDismissed,
  foldRunBars,
  progressLabel,
  runBars,
  runName,
  runningIds,
  stoppedText,
  timeLeft,
  titlePrefix,
  trackShares,
} from "./runProgress"
import { testTrial } from "./testTrial"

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

describe("foldRunBars", () => {
  const stopped = (batch_id: string) => batch({ batch_id, state: "stopped" })

  it("leads with the newest running batch and says what the others are", () => {
    const shown = [
      stopped("newer"),
      batch({ batch_id: "live" }),
      stopped("old"),
    ]
    const folded = foldRunBars({ shown, moreRunning: 2 })
    expect(folded.lead?.batch_id).toBe("live")
    expect(ids(folded.others)).toEqual(["newer", "old"])
    expect(folded.othersCount).toBe(4)
    expect(folded.othersText).toBe("2 running, 2 stopped")
  })

  it("leads with the newest batch when none runs", () => {
    const folded = foldRunBars({
      shown: [stopped("newer"), stopped("old")],
      moreRunning: 0,
    })
    expect(folded.lead?.batch_id).toBe("newer")
    expect(folded.othersText).toBe("1 stopped")
  })

  it("has no others for a single bar", () => {
    const folded = foldRunBars({ shown: [stopped("only")], moreRunning: 0 })
    expect(folded.othersCount).toBe(0)
  })
})

describe("a running batch", () => {
  // "old" and "stopped" ran, then "live" started. "older-sift" recorded no progress.
  const progress = [
    batch({ batch_id: "live" }),
    batch({ batch_id: "stopped", state: "stopped" }),
    batch({ batch_id: "old", state: "finished" }),
  ]
  const running = runningIds(progress)
  const trials = ["older-sift", "old", "stopped", "live"].map((batch_id, day) =>
    testTrial({ batch_id, started_at: `2026-12-0${day + 1}T00:00:00Z` })
  )

  it("is neither the newest batch nor the one a change is taken from", () => {
    expect(newestFinished(groupByBatch(trials), running)?.id).toBe("stopped")
    const comparable = groupByBatch(finishedTrials(trials, running))
    expect(previousBatch(comparable, "live")).toBeNull()
    expect(previousBatch(comparable, "stopped")?.id).toBe("old")
    expect(previousBatch(comparable, "old")?.id).toBe("older-sift")
  })

  it("is passed over as the baseline of a later batch", () => {
    const comparable = finishedTrials(trials, new Set(["stopped"]))
    expect(previousBatch(groupByBatch(comparable), "live")?.id).toBe("old")
  })

  it("is used when it is the only batch", () => {
    const only = groupByBatch(trials.slice(3))
    expect(newestFinished(only, running)?.id).toBe("live")
  })

  it("keeps on a chart only what has no finished batch", () => {
    const rate = { rate: 1, trials: 1 }
    const point = (batchId: string, ...configs: string[]) => ({
      batchId,
      startedAt: START,
      configs: Object.fromEntries(configs.map((config) => [config, rate])),
    })
    const points = [point("old", "a"), point("live", "a", "new")]
    expect(finishedPoints(points, running)).toEqual([
      points[0],
      point("live", "new"),
    ])
    expect(finishedPoints(points.slice(1), running)).toEqual(points.slice(1))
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
