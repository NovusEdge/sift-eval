import { expect, it } from "vitest"

import type { TrialVerdict } from "../api"
import {
  type Consistency,
  consistencyByConfig,
  gradedTaskCount,
  outcomesByState,
} from "./consistency"
import { testTrial } from "./testTrial"

function repeats(task: string, verdicts: TrialVerdict[], config = "default") {
  return verdicts.map((verdict) =>
    testTrial({ task, verdict, config_slug: config })
  )
}

const tasksIn = (entry: Consistency) => ({
  fail: entry.fail.map(({ task }) => task),
  mixed: entry.mixed.map(({ task }) => task),
  pass: entry.pass.map(({ task }) => task),
  oneRun: entry.oneRun.map(({ task }) => task),
  noVerdict: entry.noVerdict.map(({ task }) => task),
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

it("puts each task in one list by how its graded repeats agree", () => {
  const [entry] = consistencyByConfig([
    ...repeats("broken", ["fail", "fail"]),
    ...repeats("flaky", ["pass", "fail"]),
    ...repeats("pass-or-undecided", ["pass", "uncertain"]),
    ...repeats("fail-or-undecided", ["fail", "uncertain"]),
    ...repeats("steady", ["pass", "pass"]),
    ...repeats("steady-with-an-error", ["pass", "error", "pass"]),
    ...repeats("once", ["fail"]),
    ...repeats("once-with-an-error", ["pass", "error"]),
    ...repeats("undecided", ["uncertain", "uncertain"]),
    ...repeats("undecided-once", ["uncertain"]),
    ...repeats("never-graded", ["ungraded", "error"]),
    ...repeats("not-run-by-default", ["pass", "pass"], "careful"),
  ]).filter(({ config }) => config === "default")

  expect(tasksIn(entry)).toEqual({
    fail: ["broken"],
    mixed: ["fail-or-undecided", "flaky", "pass-or-undecided"],
    pass: ["steady", "steady-with-an-error"],
    oneRun: ["once", "once-with-an-error"],
    noVerdict: ["never-graded", "undecided", "undecided-once"],
  })
})

it("draws a task that ran once by that run's result, among the outcomes", () => {
  const [entry] = consistencyByConfig([
    ...repeats("broken", ["fail", "fail"]),
    ...repeats("failed-once", ["fail"]),
    ...repeats("flaky", ["pass", "fail"]),
    ...repeats("passed-once", ["pass", "error"]),
    ...repeats("undecided-once", ["uncertain"]),
  ])
  const { fail, mixed, pass } = outcomesByState(entry)

  expect([fail, mixed, pass].map((tasks) => tasks.map((t) => t.task))).toEqual([
    ["broken", "failed-once"],
    ["flaky"],
    ["passed-once"],
  ])
})

it("lists configs by the share that always fails, then mixed, then none", () => {
  const result = consistencyByConfig([
    ...repeats("a", ["pass"], "one-run-only"),
    ...repeats("a", ["pass", "pass"], "steady"),
    ...repeats("a", ["pass", "fail"], "flaky"),
    ...repeats("a", ["fail", "fail"], "broken"),
  ])
  expect(result.map(({ config }) => config)).toEqual([
    "broken",
    "flaky",
    "steady",
    "one-run-only",
  ])
})

it("opens the earliest run that did not pass", () => {
  const run = (trial_id: string, verdict: TrialVerdict, hour: number) =>
    testTrial({ trial_id, verdict, started_at: `2026-12-01T1${hour}:00:00Z` })
  const [entry] = consistencyByConfig([
    run("later-fail", "fail", 3),
    run("first-pass", "pass", 1),
    run("first-fail", "fail", 2),
  ])
  expect(entry.mixed[0].opens).toBe("first-fail")
})
