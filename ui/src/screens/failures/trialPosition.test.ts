import { expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"

import { trialPosition } from "./trialPosition"

// Grid order: worst (careful, then default twice), then solid (default only, so an empty cell).
const first = testTrial({
  task: "worst",
  config_slug: "careful",
  verdict: "fail",
})
const second = testTrial({ task: "worst", verdict: "fail" })
const third = testTrial({ task: "worst", verdict: "fail" })
const last = testTrial({ task: "solid" })
const trials = [last, third, first, second]

it("goes through a cell's repeats, then on to the next cell", () => {
  expect(trialPosition(trials, second.trial_id)).toEqual({
    repeat: 1,
    repeats: 2,
    inWalk: null,
    previous: first,
    next: third,
  })
})

it("skips an empty cell when it moves to the next row", () => {
  expect(trialPosition(trials, third.trial_id)?.next).toBe(last)
})

it("stops at both ends of the grid", () => {
  expect(trialPosition(trials, first.trial_id)?.previous).toBeNull()
  expect(trialPosition(trials, last.trial_id)?.next).toBeNull()
})

it("walks only the given trials, and the grid's order from a trial outside them", () => {
  const walk = [first, last]
  expect(trialPosition(trials, first.trial_id, walk)?.next).toBe(last)
  expect(trialPosition(trials, last.trial_id, walk)?.previous).toBe(first)
  expect(trialPosition(trials, last.trial_id, walk)?.next).toBeNull()
  expect(trialPosition(trials, second.trial_id, walk)?.next).toBe(third)
})

it("counts the trial's place in the walk, and not from outside it", () => {
  const walk = [first, third, last]
  expect(trialPosition(trials, third.trial_id, walk)?.inWalk).toEqual({
    step: 2,
    steps: 3,
  })
  expect(trialPosition(trials, second.trial_id, walk)?.inWalk).toBeNull()
})

it("has no position for a trial the filters left out", () => {
  expect(trialPosition(trials, "elsewhere")).toBeNull()
})
