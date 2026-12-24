import { describe, expect, it } from "vitest"

import { testTrial } from "@/lib/data/testTrial"

import { radarChoice, radarConfigs, radarSpokes } from "./radarData"

/** One graded trial of the config on each task, passed unless said otherwise. */
const ran = (
  config_slug: string,
  tasks: string,
  verdict: "pass" | "fail" | "error" = "pass"
) => tasks.split(" ").map((task) => testTrial({ config_slug, task, verdict }))

describe("radarSpokes", () => {
  it("counts each config's passed of graded on the tasks they share", () => {
    const trials = [
      ...ran("a", "one two"),
      ...ran("a", "one", "fail"),
      ...ran("b", "one two", "fail"),
    ]
    expect(radarSpokes(trials, ["a", "b"]).spokes).toEqual([
      {
        task: "one",
        tallies: [
          { passed: 1, graded: 2 },
          { passed: 0, graded: 1 },
        ],
      },
      {
        task: "two",
        tallies: [
          { passed: 1, graded: 1 },
          { passed: 0, graded: 1 },
        ],
      },
    ])
  })

  it("leaves out and counts a task that some config has no graded trial on", () => {
    const trials = [
      ...ran("a", "one two three"),
      ...ran("b", "one"),
      // Run, but in no pass rate.
      ...ran("b", "two", "error"),
    ]
    const { spokes, leftOut } = radarSpokes(trials, ["a", "b"])
    expect(spokes.map(({ task }) => task)).toEqual(["one"])
    expect(leftOut).toBe(2)
  })

  it("has no spoke without a config", () => {
    expect(radarSpokes(ran("a", "one"), []).spokes).toEqual([])
  })
})

describe("radarConfigs", () => {
  it("passes over a config that would leave fewer than 3 spokes", () => {
    const trials = [
      ...ran("first", "one two three four"),
      ...ran("elsewhere", "five six seven"),
      ...ran("two-shared", "one two"),
      ...ran("next", "two three four"),
      ...ran("ungraded", "one two three", "error"),
    ]
    const ranked = ["first", "elsewhere", "ungraded", "two-shared", "next"]
    expect(radarConfigs(trials, ranked, 5)).toEqual({
      drawn: ["first", "next"],
      skipped: ["elsewhere", "two-shared"],
    })
  })

  it("stops at the most it may draw", () => {
    const trials = ["a", "b", "c"].flatMap((c) => ran(c, "one two three"))
    expect(radarConfigs(trials, ["a", "b", "c"], 2).drawn).toEqual(["a", "b"])
  })
})

describe("radarChoice", () => {
  const trials = [
    ...ran("a", "one two three"),
    ...ran("b", "four five six"),
    ...ran("broken", "one", "error"),
  ]
  const series = ["a", "b", "broken"].map((config) => ({
    config,
    color: "grey" as const,
  }))

  it("draws what a person picked, even where it shares no task", () => {
    const { drawn, skipped } = radarChoice(trials, series, ["b", "a"])
    expect(drawn).toEqual(["a", "b"])
    expect(skipped).toEqual([])
  })

  it("offers only the configs with a graded trial", () => {
    const { drawable } = radarChoice(trials, series, null)
    expect(drawable.map(({ config }) => config)).toEqual(["a", "b"])
  })
})
