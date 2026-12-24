import { expect, it } from "vitest"

import type { TrialVerdict } from "../api"
import { consistencyByConfig, gradedTaskCount } from "./consistency"
import { failuresGrid } from "./grid"
import { testTrial } from "./testTrial"

function repeats(task: string, verdicts: TrialVerdict[], config = "default") {
  return verdicts.map((verdict) =>
    testTrial({ task, verdict, config_slug: config })
  )
}

it("lists configs in the order the failures grid does", () => {
  const trials = ["fast", "Careful", "Zero", "default"].map((config_slug) =>
    testTrial({ config_slug })
  )
  const configs = consistencyByConfig(trials).map(({ config }) => config)
  expect(configs).toEqual(failuresGrid(trials).configs)
})

it("counts a task once, and only when a trial of it was graded", () => {
  const trials = [
    ...repeats("steady", ["pass", "pass"]),
    ...repeats("steady", ["fail"], "careful"),
    ...repeats("undecided", ["uncertain"]),
    ...repeats("cannot-be-graded", ["error", "ungraded"]),
  ]
  expect(gradedTaskCount(trials)).toBe(2)
})

it("sorts each config's tasks by how their repeats ended", () => {
  const result = consistencyByConfig([
    ...repeats("steady", ["pass", "pass"]),
    ...repeats("steady-with-an-error", ["pass", "error"]),
    ...repeats("flaky", ["pass", "fail"]),
    ...repeats("broken", ["fail", "fail"]),
    ...repeats("half-decided", ["fail", "uncertain"]),
    ...repeats("undecided", ["uncertain", "uncertain"]),
    ...repeats("never-graded", ["ungraded"]),
    ...repeats("flaky", ["pass"], "careful"),
  ])
  expect(result).toEqual([
    {
      config: "careful",
      tasks: 1,
      passEvery: ["flaky"],
      passSometimes: [],
      neverPassed: [],
      alwaysFail: [],
      sometimesFail: [],
      neverFailed: ["flaky"],
    },
    {
      config: "default",
      tasks: 6,
      passEvery: ["steady", "steady-with-an-error"],
      passSometimes: ["flaky"],
      neverPassed: ["broken", "half-decided", "undecided"],
      alwaysFail: ["broken"],
      sometimesFail: ["flaky", "half-decided"],
      neverFailed: ["steady", "steady-with-an-error", "undecided"],
    },
  ])
})
