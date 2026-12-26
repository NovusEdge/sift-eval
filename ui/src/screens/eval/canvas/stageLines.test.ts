import { describe, expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"

import type { ChainCheck } from "../checkResults"
import { checkLine, configsLine, tasksLine, verdictLine } from "./stageLines"

const check = (results: ChainCheck["results"]): ChainCheck =>
  ({
    name: "guard",
    type: "diff_guard",
    layer: "process",
    required: true,
    results,
  }) as ChainCheck

const task = (name: string) => ({
  name,
  prompt: "",
  tags: [],
  has_hidden_tests: false,
})

describe("checkLine", () => {
  it("counts the fails", () => {
    const results = {
      ran: 198,
      passed: 94,
      undecided: 0,
      failed: 104,
      errors: 0,
    }
    expect(checkLine(check(results))).toEqual({
      text: "fails 104 of 198",
      isAmber: false,
    })
  })
  it("marks a check that never failed in amber", () => {
    const results = { ran: 50, passed: 50, undecided: 0, failed: 0, errors: 0 }
    expect(checkLine(check(results))).toEqual({
      text: "never failed in 50",
      isAmber: true,
    })
  })
  it("says nothing without results", () => {
    expect(checkLine(check(null))).toBeNull()
    const none = { ran: 0, passed: 0, undecided: 0, failed: 0, errors: 0 }
    expect(checkLine(check(none))).toBeNull()
  })
})

describe("tasksLine", () => {
  it("names the worst task over its graded trials", () => {
    const trials = [
      testTrial({ task: "easy", verdict: "pass" }),
      testTrial({ task: "hard", verdict: "fail" }),
    ]
    expect(tasksLine([task("easy"), task("hard")], trials)).toBe(
      "worst: hard, 0 of 1 pass"
    )
  })
  it("says nothing when no task was graded", () => {
    const trials = [testTrial({ task: "easy", verdict: "error" })]
    expect(tasksLine([task("easy")], trials)).toBeNull()
    expect(tasksLine([task("easy")], null)).toBeNull()
  })
})

describe("configsLine", () => {
  it("names the config with the most passes", () => {
    const trials = [
      testTrial({ config_slug: "slow", verdict: "fail" }),
      testTrial({ config_slug: "fast", verdict: "pass" }),
    ]
    expect(configsLine(["slow", "fast"], trials)).toBe(
      "best: fast, 1 of 1 pass"
    )
  })
  it("gives a tie to the first config in the eval's order", () => {
    const trials = [
      testTrial({ config_slug: "fast", verdict: "pass" }),
      testTrial({ config_slug: "slow", verdict: "pass" }),
    ]
    expect(configsLine(["slow", "fast"], trials)).toBe(
      "best: slow, 1 of 1 pass"
    )
  })
})

describe("verdictLine", () => {
  it("says nothing without trials", () => {
    expect(verdictLine(null)).toBeNull()
    expect(verdictLine([])).toBeNull()
  })
})
