import { describe, expect, it } from "vitest"

import type { TrialListItem, TrialVerdict } from "@/lib/api"
import { passRateSeries, type SeriesPoint } from "@/lib/data/series"

import { failureBatches, opensOnTrials, trialStrip } from "./trialForms"

let nextId = 0
const trial = (
  config: string,
  batch: string | null,
  verdict: TrialVerdict = "pass",
  minute = 0
) =>
  ({
    trial_id: `t${nextId++}`,
    task: "task",
    config_slug: config,
    batch_id: batch,
    verdict,
    started_at: `2026-12-24T10:${String(minute).padStart(2, "0")}:00Z`,
  }) as TrialListItem

const point = (rates: Record<string, number>): SeriesPoint => ({
  batchId: "b",
  startedAt: "2026-12-24T10:00:00Z",
  configs: Object.fromEntries(
    Object.entries(rates).map(([config, rate]) => [
      config,
      { rate, trials: 10 },
    ])
  ),
})

describe("opensOnTrials", () => {
  it("opens on trials when every shown config is at 90% or more", () => {
    const points = [point({ a: 1 }), point({ a: 0.9, b: 1 })]
    expect(opensOnTrials(points, ["a", "b"])).toBe(true)
  })

  it("opens on lines when one batch of a shown config is below", () => {
    const points = [point({ a: 1 }), point({ a: 0.89 })]
    expect(opensOnTrials(points, ["a"])).toBe(false)
  })

  it("ignores configs that are not shown", () => {
    expect(opensOnTrials([point({ a: 1, low: 0.2 })], ["a"])).toBe(true)
  })

  it("opens on lines when no shown config has a rate", () => {
    expect(opensOnTrials([point({ a: 1 })], ["b"])).toBe(false)
  })
})

describe("failureBatches", () => {
  const trials = [
    trial("a", "first", "pass"),
    trial("a", "first", "fail", 1),
    trial("b", "first", "error", 2),
    trial("other", "second", "pass", 3),
    trial("a", "third", "pass", 4),
  ]
  const batches = failureBatches(passRateSeries(trials), ["a", "b"], trials)

  it("leaves out a batch where no shown config ran", () => {
    expect(batches.map(({ batchId }) => batchId)).toEqual(["first", "third"])
  })

  it("tells a config that failed nothing from one that did not run", () => {
    expect(batches[1].ran.a).toEqual({ failed: 0, passed: 1, graded: 1 })
    expect(batches[1].ran.b).toBeUndefined()
  })

  it("has no share for a config with only ungraded trials", () => {
    expect(batches[0].ran.a.failed).toBe(0.5)
    expect(batches[0].ran.b).toEqual({ failed: null, passed: 0, graded: 0 })
  })
})

describe("trialStrip", () => {
  const trials = [
    trial("a", null, "pass", 0),
    trial("a", "later", "pass", 3),
    trial("a", "early", "pass", 2),
    trial("a", "early", "fail", 1),
  ]
  const [untracked, later, secondOfEarly, firstOfEarly] = trials

  it("goes oldest first by batch, with no batch last and a gap between", () => {
    const { marks, notDrawn } = trialStrip(trials, 500)
    expect(marks.map((mark) => mark.trial)).toEqual([
      firstOfEarly,
      secondOfEarly,
      later,
      untracked,
    ])
    const steps = marks.slice(1).map((mark, i) => mark.x - marks[i].x)
    expect(steps[1]).toBeGreaterThan(steps[0])
    expect(steps[2]).toBe(steps[1])
    expect(notDrawn).toBe(0)
  })

  it("orders trials of the same second as their repeats are numbered", () => {
    // Listed newest first, as the server does.
    const [third, second, first] = [3, 2, 1].map((n) => ({
      ...trial("a", "one"),
      trial_id: `same-${n}`,
    }))
    const { marks } = trialStrip([third, second, first], 500)
    expect(marks.map((mark) => mark.trial)).toEqual([first, second, third])
  })

  it("keeps the newest trials that fit and counts the rest", () => {
    const many = Array.from({ length: 100 }, (_, i) =>
      trial("a", "one", "pass", i % 60)
    )
    const narrow = trialStrip(many, 200)
    const wide = trialStrip(many, 600)
    expect(narrow.width).toBeLessThanOrEqual(200)
    expect(narrow.marks.length + narrow.notDrawn).toBe(100)
    expect(wide.marks.length).toBeGreaterThan(narrow.marks.length)
    expect(narrow.marks.at(-1)!.trial).toBe(wide.marks.at(-1)!.trial)
    expect(narrow.marks[0].x).toBe(0)
  })
})
