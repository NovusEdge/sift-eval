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
    expect(checkLine(check(results), true)).toEqual({
      text: "fails 104 of 198",
      isAmber: false,
    })
  })
  it("marks a check that passed every trial in amber", () => {
    const results = { ran: 50, passed: 50, undecided: 0, failed: 0, errors: 0 }
    expect(checkLine(check(results), true)).toEqual({
      text: "never failed in 50",
      isAmber: true,
    })
  })
  it.each([
    [{ errors: 10 }, "could not grade 10 of 10"],
    [{ undecided: 10 }, "undecided 10 of 10"],
    [
      { passed: 5, errors: 2, undecided: 3 },
      "could not grade 2 of 10 · undecided 3",
    ],
    [{ passed: 5, failed: 4, errors: 1 }, "fails 4 of 10 · could not grade 1"],
  ])("does not call %o a possible blind spot", (counts, text) => {
    const none = { ran: 10, passed: 0, undecided: 0, failed: 0, errors: 0 }
    expect(checkLine(check({ ...none, ...counts }), true)).toEqual({
      text,
      isAmber: false,
    })
  })
  it("says a check never ran once the counts are there", () => {
    const none = { ran: 0, passed: 0, undecided: 0, failed: 0, errors: 0 }
    const neverRan = { text: "never ran", isAmber: false }
    expect(checkLine(check(null), true)).toEqual(neverRan)
    expect(checkLine(check(none), true)).toEqual(neverRan)
    expect(checkLine(check(null), false)).toBeNull()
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
  it("names no worst task when every graded one passes", () => {
    const trials = [testTrial({ task: "easy", verdict: "pass" })]
    expect(tasksLine([task("easy"), task("untried")], trials)).toBe(
      "all graded tasks pass"
    )
  })
  it("says nothing when no task was graded", () => {
    const trials = [testTrial({ task: "easy", verdict: "error" })]
    expect(tasksLine([task("easy")], trials)).toBeNull()
    expect(tasksLine([task("easy")], null)).toBeNull()
  })
})

describe("configsLine", () => {
  const trial = (config_slug: string, verdict: "pass" | "fail") =>
    testTrial({ config_slug, verdict })

  it("ranks by pass rate, not by the count of passes", () => {
    const trials = [
      trial("many", "pass"),
      trial("many", "pass"),
      trial("many", "fail"),
      trial("few", "pass"),
    ]
    expect(configsLine(["many", "few"], trials)).toBe("best: few, 1 of 1 pass")
  })
  it("breaks a tie on rate by more graded trials", () => {
    const trials = [
      trial("once", "pass"),
      trial("twice", "pass"),
      trial("twice", "pass"),
    ]
    expect(configsLine(["once", "twice"], trials)).toBe(
      "best: twice, 2 of 2 pass"
    )
  })
  it("says nothing when no config was graded", () => {
    const trials = [testTrial({ config_slug: "slow", verdict: "error" })]
    expect(configsLine(["slow"], trials)).toBeNull()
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
