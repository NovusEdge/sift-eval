import { describe, expect, it } from "vitest"

import type { TrialListItem } from "@/lib/api"
import { testTrial } from "@/lib/data/testTrial"

import {
  intervalByTrial,
  tasksByEase,
  tasksForm,
  trialsForm,
  wilsonInterval,
} from "./passRateForms"

const trial = (
  config_slug: string,
  task: string,
  verdict: TrialListItem["verdict"],
  second = 0
) =>
  testTrial({
    config_slug,
    task,
    verdict,
    started_at: `2026-12-01T10:00:0${second}Z`,
  })

const trials = [
  trial("a", "easy", "pass", 1),
  trial("a", "hard", "fail", 2),
  trial("a", "hard", "pass", 3),
  trial("b", "hard", "fail", 1),
  trial("once", "easy", "pass", 1),
]

describe("trialsForm", () => {
  it("counts in start order, not in the order given", () => {
    const newestFirst = [
      trial("a", "hard", "pass", 3),
      trial("a", "easy", "pass", 2),
      trial("a", "hard", "fail", 1),
    ]
    const [line] = trialsForm(newestFirst, ["a"]).lines
    expect(line.values).toEqual([0, 0.5, 0.75])
  })

  it("gives a config with one trial one point", () => {
    const { lines } = trialsForm(trials, ["a", "once"])
    expect(lines[1].values).toEqual([1, null, null])
  })

  it("leaves out a config with nothing graded", () => {
    const errored = [trial("e", "easy", "error")]
    expect(trialsForm(errored, ["e"]).lines).toEqual([])
  })
})

describe("tasksForm", () => {
  it("puts the easiest task first and breaks a tie by name", () => {
    const ranked = [trial("a", "ant", "fail"), trial("a", "zed", "pass")]
    expect(tasksByEase(ranked)).toEqual(["zed", "ant"])
    const tied = [trial("a", "zed", "pass"), trial("a", "ant", "pass")]
    expect(tasksByEase(tied)).toEqual(["ant", "zed"])
  })

  it("ends each line at the config's pass rate", () => {
    expect(tasksForm(trials, ["a"]).lines[0].values).toEqual([1, 0.75])
  })

  it("skips a task the config did not run", () => {
    const { lines } = tasksForm(trials, ["b", "once"])
    expect(lines[0].values).toEqual([null, 0])
    expect(lines[1].values).toEqual([1, 1])
  })
})

describe("wilsonInterval", () => {
  it("matches the score interval", () => {
    const { low, high } = wilsonInterval(8, 10)
    expect(low).toBeCloseTo(0.49, 2)
    expect(high).toBeCloseTo(0.943, 2)
  })

  it("is given after each graded trial", () => {
    expect(intervalByTrial(trials, "a")).toEqual([
      wilsonInterval(1, 1),
      wilsonInterval(1, 2),
      wilsonInterval(2, 3),
    ])
  })
})
