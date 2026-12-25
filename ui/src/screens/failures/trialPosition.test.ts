import { expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"

import {
  drawnRows,
  MOST_ROWS,
  pickerRows,
  trialPosition,
} from "./trialPosition"

const careful = testTrial({
  task: "worst",
  config_slug: "careful",
  verdict: "fail",
})
// Repeats of one cell, in the order they ran.
const first = testTrial({ task: "worst", verdict: "fail" })
const second = testTrial({ task: "worst", verdict: "fail" })
const third = testTrial({ task: "worst" })
const solid = testTrial({ task: "solid" })
const trials = [solid, third, careful, second, first]

it("counts and steps through the cell's repeats without a finding", () => {
  expect(trialPosition(trials, second.trial_id)).toEqual({
    repeat: 2,
    repeats: 3,
    set: [first, second, third],
    isWalk: false,
    step: 2,
    previous: first,
    next: third,
  })
})

it("stops at both ends of the cell, not going on into the grid", () => {
  expect(trialPosition(trials, first.trial_id)?.previous).toBeNull()
  expect(trialPosition(trials, third.trial_id)?.next).toBeNull()
  expect(trialPosition(trials, careful.trial_id)).toMatchObject({
    previous: null,
    next: null,
  })
})

it("counts and steps through a finding's trials", () => {
  const walk = [careful, first, solid]
  expect(trialPosition(trials, first.trial_id, walk)).toMatchObject({
    set: walk,
    isWalk: true,
    step: 2,
    previous: careful,
    next: solid,
  })
  expect(trialPosition(trials, careful.trial_id, walk)?.previous).toBeNull()
  expect(trialPosition(trials, solid.trial_id, walk)?.next).toBeNull()
})

it("uses the cell for a trial the finding does not hold", () => {
  const position = trialPosition(trials, third.trial_id, [careful, first])
  expect(position).toMatchObject({ isWalk: false, step: 3, previous: second })
})

it("has no position for a trial the filters left out", () => {
  expect(trialPosition(trials, "elsewhere")).toBeNull()
})

const long = Array.from({ length: MOST_ROWS + 50 }, (_, index) => ({
  trial: testTrial({ reason: index === MOST_ROWS + 40 ? "docs" : "tests" }),
  repeat: null,
}))

it("keeps the current trial in a list cut at the cap", () => {
  const current = long[MOST_ROWS + 20]
  const { drawn, isCut } = drawnRows(long, "", current.trial.trial_id)
  expect(drawn).toEqual([...long.slice(0, MOST_ROWS), current])
  expect(isCut).toBe(true)
})

it("searches the reason, past the cap too", () => {
  expect(drawnRows(long, "DOCS task-a", undefined)).toEqual({
    drawn: [long[MOST_ROWS + 40]],
    isCut: false,
  })
})

it("numbers a repeat only where the set has several of its cell", () => {
  const rows = pickerRows(trials, [careful, second, third, solid])
  expect(rows.map((row) => row.repeat)).toEqual([null, 2, 3, null])
})
