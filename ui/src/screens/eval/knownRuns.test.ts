import { describe, expect, it } from "vitest"

import type { KnownRunEntry } from "@/lib/api"

import { rightAnswer, waitingText } from "./knownRuns"

const run = (changes: Partial<KnownRunEntry> = {}): KnownRunEntry => ({
  task: "t1",
  name: "good",
  why: "read it",
  verdict: "pass",
  checks: {},
  grader: null,
  suggested: false,
  has_steps: true,
  ...changes,
})

describe("rightAnswer", () => {
  it("names the verdict and the checks, and leaves out a verdict nobody gave", () => {
    expect(
      rightAnswer(run({ checks: { tests: "fail" }, verdict: "fail" }))
    ).toBe("The trial has to fail. Check tests has to answer fail.")
    expect(rightAnswer(run({ checks: { tests: "pass" }, verdict: null }))).toBe(
      "Check tests has to answer pass."
    )
  })
})

describe("waitingText", () => {
  it("counts only the runs nobody has confirmed", () => {
    expect(waitingText([run()])).toBeNull()
    expect(waitingText([run(), run({ suggested: true })])).toBe(
      "1 known run to confirm"
    )
  })
})
