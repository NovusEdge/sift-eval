import { describe, expect, it } from "vitest"

import type { BatchProgress } from "@/lib/api"
import { testTrial } from "@/lib/data/testTrial"

import { overviewSentence } from "./sentence"

const said = (trials: Parameters<typeof overviewSentence>[0]) => {
  const { lead, outcomes } = overviewSentence(trials)
  return [lead, ...outcomes.map(({ text }) => text)].join(", ")
}

describe("overviewSentence", () => {
  it("names the one batch and counts what it ran", () => {
    const batch_id = "20261224-161700-6f148c"
    const trials = [
      testTrial({ batch_id, config_slug: "a", task: "one" }),
      testTrial({ batch_id, config_slug: "b", task: "one", verdict: "fail" }),
    ]
    expect(said(trials)).toBe(
      "Batch 6f148c ran 2 configs on 1 task: 2 trials, 1 passed, 1 failed"
    )
  })

  it("counts several batches, and names errors and ungraded trials", () => {
    const trials = [
      testTrial({ batch_id: "x", verdict: "error" }),
      testTrial({ batch_id: "y", verdict: "ungraded" }),
    ]
    expect(said(trials)).toBe(
      "2 batches ran 1 config on 1 task: 2 trials, 0 passed, 0 failed, 1 grading error, 1 without a grade"
    )
  })

  it("says a running batch shown alone is running, and how far", () => {
    const batch_id = "20261224-161700-cb3a61"
    const trials = [testTrial({ batch_id, config_slug: "a", task: "one" })]
    const running = {
      batch_id,
      state: "running",
      finished: 64,
      planned: 198,
    } as BatchProgress
    expect(overviewSentence(trials, [running]).lead).toBe(
      "Batch cb3a61 is running: 64 of 198 trials so far, 1 config on 1 task"
    )
    const stopped = { ...running, state: "stopped" } as BatchProgress
    expect(overviewSentence(trials, [stopped]).lead).toMatch(/cb3a61 ran /)
  })

  it("says so where trials have no batch", () => {
    expect(said([testTrial({ batch_id: null })])).toMatch(
      /^Untracked runs covered 1 config/
    )
    const mixed = [testTrial({ batch_id: "x" }), testTrial({ batch_id: null })]
    expect(said(mixed)).toMatch(/^Batch x and untracked runs covered/)
  })
})
