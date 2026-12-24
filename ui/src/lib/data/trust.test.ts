import { describe, expect, it } from "vitest"

import { testTrial } from "./testTrial"
import {
  changeWarning,
  rateWarning,
  taskSetChange,
  trustMark,
  trustReasons,
} from "./trust"

const NOTHING_SHAKY = { stale_trials: [], uncertain_trials: [] }

/** Trials of one task, the first `passes` of them passing. */
const trialsOf = (count: number, passes: number) =>
  Array.from({ length: count }, (_, i) =>
    testTrial({ verdict: i < passes ? "pass" : "fail" })
  )

const threeTrials = [testTrial(), testTrial(), testTrial()]

function mark(
  low: number,
  high: number,
  comparedWith: number | null = null,
  trials = threeTrials
) {
  const range = { rate: low, low, high }
  return trustMark({ range, trials, threshold: 0.05, comparedWith })
}

describe("trustMark", () => {
  it("marks the rate only when the range is wider than the threshold", () => {
    // 0.75 - 0.7 is a little over 0.05 in floating point.
    expect(mark(0.7, 0.75)).toBeNull()
    expect(mark(0.7, 0.76)).toBe("rate")
  })

  it("marks the change instead when the range crosses the compared value", () => {
    expect(mark(0.6, 0.8, 0.7)).toBe("change")
    expect(mark(0.69, 0.71, 0.7)).toBe("change")
  })

  it("does not mark the change when the range only touches the compared value", () => {
    expect(mark(0.7, 0.72, 0.7)).toBeNull()
    expect(mark(0.6, 0.7, 0.7)).toBe("rate")
    expect(mark(0.7, 0.7, 0.7)).toBeNull()
  })

  it("marks any number built on fewer than 3 graded trials", () => {
    const twoGraded = [
      testTrial(),
      testTrial(),
      testTrial({ verdict: "ungraded" }),
    ]
    expect(mark(1, 1, null, twoGraded)).toBe("few-trials")
    expect(mark(0, 1, 0.5, twoGraded)).toBe("few-trials")
    expect(mark(1, 1, null, threeTrials)).toBeNull()
  })
})

describe("trustReasons", () => {
  it("counts only the shaky trials behind this number", () => {
    const [first, second] = threeTrials
    const summary = {
      stale_trials: [first, second],
      uncertain_trials: [first, testTrial({ config_slug: "another" })],
    }
    expect(trustReasons(threeTrials, summary)).toEqual([
      { reason: "stale", count: 2 },
      { reason: "undecided", count: 1 },
    ])
  })

  it("names each gap that could change a verdict, with its graded trials", () => {
    const timedOut = "run stopped at its timeout"
    const trials = [
      testTrial({ record_gaps: ["no steps recorded", timedOut] }),
      testTrial({ record_gaps: [timedOut, "diff truncated"] }),
      testTrial({ record_gaps: ["diff capture failed"] }),
      testTrial(),
      testTrial({ verdict: "error", record_gaps: ["diff truncated"] }),
    ]
    const summary = { stale_trials: [trials[3]], uncertain_trials: [] }
    expect(trustReasons(trials, summary)).toEqual([
      { reason: "stale", count: 1 },
      { reason: timedOut, count: 2 },
      { reason: "diff truncated", count: 1 },
      { reason: "diff capture failed", count: 1 },
    ])
  })

  it("gives the number of graded trials when there are too few", () => {
    expect(trustReasons([testTrial()], NOTHING_SHAKY)).toEqual([
      { reason: "few-trials", count: 1 },
    ])
    expect(trustReasons(threeTrials, NOTHING_SHAKY)).toEqual([])
  })
})

describe("rateWarning and changeWarning", () => {
  // Three of four pass and one passing trial is stale, so the rate is 0.5 to 0.75.
  const trials = trialsOf(4, 3)
  const summary = { ...NOTHING_SHAKY, stale_trials: [trials[0]] }
  const warningsAgainst = (rate: number) => ({
    rate: rateWarning(trials, summary, { threshold: 0.05, comparedWith: rate }),
    change: changeWarning(trials, { rate, trials: trialsOf(4, 1) }, summary),
  })
  const oneStale = { reasons: [{ reason: "stale", count: 1 }], shakyTrials: 1 }

  it("warns about the rate when a wide range leaves the change as it is", () => {
    expect(warningsAgainst(0.25)).toEqual({ rate: oneStale, change: null })
  })

  it("warns about the change instead when the range crosses the previous rate", () => {
    expect(warningsAgainst(0.6)).toEqual({ rate: null, change: oneStale })
  })

  it("warns about a change when either batch has fewer than 3 graded trials", () => {
    const change = (count: number, previousCount: number) => {
      const previous = { rate: 0, trials: trialsOf(previousCount, 0) }
      return changeWarning(trialsOf(count, count), previous, NOTHING_SHAKY)
    }
    expect(change(3, 3)).toBeNull()
    expect(change(2, 3)?.reasons).toEqual([{ reason: "few-trials", count: 2 }])
    expect(change(3, 2)?.reasons.map(({ count }) => count)).toEqual([2])
    expect(change(1, 2)?.reasons.map(({ count }) => count)).toEqual([1, 2])
  })

  const onTask = (task: string) =>
    [1, 2, 3].map(() => testTrial({ task, config_slug: "default" }))

  it("warns about a change between different tasks, without the trials' own doubts", () => {
    const stale = { ...NOTHING_SHAKY, stale_trials: [trials[0]] }
    const previous = { rate: 0.25, trials: onTask("other") }
    expect(changeWarning(trials, previous, stale)).toEqual({
      reasons: [{ reason: "task before, 1 other task now", count: 1 }],
    })
  })

  it("gives one warning with both reasons", () => {
    const previous = { rate: 0, trials: [testTrial({ task: "other" })] }
    expect(
      changeWarning(trials, previous, NOTHING_SHAKY)?.reasons.map(
        ({ reason }) => reason
      )
    ).toEqual([
      "graded in the batch before, too few to rely on",
      "task before, 1 other task now",
    ])
  })
})

describe("taskSetChange", () => {
  const ran = (...tasks: string[]) => tasks.map((task) => testTrial({ task }))
  const said = (previous: string[], now: string[]) => {
    const change = taskSetChange(ran(...now), ran(...previous))
    return change && `${change.count} ${change.reason}`
  }

  it("is nothing for the same tasks, however often each ran", () => {
    expect(said(["a", "b"], ["b", "a", "a"])).toBeNull()
  })

  it.each([
    [["a", "b"], ["c"], "2 tasks before, 1 other task now"],
    [["a"], ["b", "c"], "1 task before, 2 other tasks now"],
    [["a", "b", "c"], ["a", "b"], "3 tasks before, 2 of them now"],
    [["a"], ["a", "b"], "1 task before, 2 now, 1 shared"],
    [["a", "b", "c"], ["c", "d"], "3 tasks before, 2 now, 1 shared"],
  ])("says how %s and %s differ", (previous, now, sentence) => {
    expect(said(previous, now)).toBe(sentence)
  })

  const ranBy = (config_slug: string, count: number, from = 0) =>
    Array.from({ length: count }, (_, i) =>
      testTrial({ config_slug, task: `t${from + i}` })
    )

  it("counts the configs that changed when all configs together did not", () => {
    // Graded tasks per config, before and now.
    const sizes = [
      ["glm", 11, 10],
      ["inkling", 1, 11],
      ["muse", 1, 11],
      ["nemotron", 1, 11],
      ["kimi", 11, 11],
      ["qwen", 11, 11],
    ] as const
    const before = sizes.flatMap(([config, count]) => ranBy(config, count))
    const now = sizes.flatMap(([config, , count]) => ranBy(config, count))
    expect(taskSetChange(now, before)).toEqual({
      reason: "of 6 configs ran different tasks before",
      count: 4,
    })
  })

  it("marks two configs that swap tasks", () => {
    const before = [...ranBy("a", 1), ...ranBy("b", 1, 1)]
    const now = [...ranBy("a", 1, 1), ...ranBy("b", 1)]
    expect(taskSetChange(now, before)?.count).toBe(2)
    expect(taskSetChange(before, before)).toBeNull()
  })

  it("says so when a config ran in only one of the two batches", () => {
    const before = [...ranBy("a", 1), ...ranBy("b", 1)]
    expect(taskSetChange(ranBy("a", 1), before)).toEqual({
      reason: "of 2 configs ran in only one of the two batches",
      count: 1,
    })
  })

  it("counts only tasks with a graded trial", () => {
    const errored = testTrial({ task: "b", verdict: "error" })
    expect(taskSetChange([...ran("a"), errored], ran("a"))).toBeNull()
    expect(taskSetChange([errored], ran("a"))).toBeNull()
    expect(taskSetChange(ran("a"), [errored])).toBeNull()
  })
})
