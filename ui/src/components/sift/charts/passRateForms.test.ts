import { describe, expect, it } from "vitest"

import type { TrialListItem } from "@/lib/api"
import { suitePassRate } from "@/lib/data/passRate"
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

const own = (config: string) => trials.filter((t) => t.config_slug === config)

describe("trialsForm", () => {
  it("ends each line at the config's pass rate", () => {
    const { lines } = trialsForm(trials, ["a", "b"])
    for (const { config, values } of lines) {
      const last = values.filter((value) => value !== null).at(-1)
      expect(last).toBe(suitePassRate(own(config)))
    }
  })

  it("counts in start order, not in the order given", () => {
    const [line] = trialsForm([...trials].reverse(), ["a"]).lines
    expect(line.values).toEqual([1, 0.5, 0.75])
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
    expect(tasksByEase(trials)).toEqual(["easy", "hard"])
    const tied = [trial("a", "zed", "pass"), trial("a", "ant", "pass")]
    expect(tasksByEase(tied)).toEqual(["ant", "zed"])
  })

  it("ends each line at the config's pass rate", () => {
    for (const { config, values } of tasksForm(trials, ["a", "b"]).lines) {
      expect(values.at(-1)).toBe(suitePassRate(own(config)))
    }
  })

  it("skips a task the config did not run", () => {
    const { lines } = tasksForm(trials, ["b", "once"])
    expect(lines[0].values).toEqual([null, 0])
    expect(lines[1].values).toEqual([1, 1])
  })
})

describe("wilsonInterval", () => {
  it("matches the score interval and stays within 0 and 1", () => {
    const { low, high } = wilsonInterval(8, 10)
    expect(low).toBeCloseTo(0.49, 2)
    expect(high).toBeCloseTo(0.943, 2)
    expect(wilsonInterval(0, 1).low).toBe(0)
    expect(wilsonInterval(1, 1).high).toBeCloseTo(1, 9)
  })

  it("is given after each graded trial", () => {
    expect(intervalByTrial(trials, "a")).toEqual([
      wilsonInterval(1, 1),
      wilsonInterval(1, 2),
      wilsonInterval(2, 3),
    ])
  })
})
