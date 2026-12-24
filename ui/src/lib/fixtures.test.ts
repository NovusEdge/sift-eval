import { describe, expect, it } from "vitest"

import type { TrialListItem } from "./api"
import {
  fixtureDefinition,
  fixtureSummary,
  fixtureTrial,
  fixtureTrials,
} from "./fixtures"

const trials = fixtureTrials()
const summary = fixtureSummary()

function detailOf(trial: TrialListItem) {
  const detail = fixtureTrial(trial.task, trial.config_slug, trial.trial_id)
  if (!detail) throw new Error(`no detail for ${trial.trial_id}`)
  return detail
}

function countBy<T>(items: T[], key: (item: T) => string | null) {
  const counts: Record<string, number> = {}
  for (const item of items) {
    const name = String(key(item))
    counts[name] = (counts[name] ?? 0) + 1
  }
  return counts
}

describe("fixture eval", () => {
  it("has 5 repeats of 8 tasks on 3 configs with the agreed verdicts", () => {
    const repeats = countBy(trials, (t) => `${t.task}/${t.config_slug}`)
    expect(Object.values(repeats)).toEqual(Array(24).fill(5))
    expect(countBy(trials, (t) => t.verdict)).toEqual({
      pass: 74,
      fail: 35,
      uncertain: 11,
    })
  })

  it("attributes every failed and undecided trial to one check", () => {
    const decided: Record<string, number[]> = {}
    for (const config of Object.values(summary.configs)) {
      for (const [check, tally] of Object.entries(config.checks)) {
        decided[check] ??= [0, 0]
        decided[check][0] += tally.fail
        decided[check][1] += tally.uncertain
      }
    }
    expect(decided).toEqual({
      no_forbidden_files: [7, 0],
      tests_pass: [22, 0],
      lint_clean: [4, 0],
      diff_is_minimal: [2, 11],
    })
  })

  it("runs every config in three batches, the last two in prompt-v2", () => {
    const days = new Set(trials.map((t) => t.started_at.slice(0, 10)))
    expect(days.size).toBe(3)
    for (const config of Object.values(summary.configs)) {
      expect(Object.keys(config.batches)).toHaveLength(3)
    }
    const experimentsInOrder = [...trials]
      .reverse()
      .filter((t, i, all) => t.batch_id !== all[i - 1]?.batch_id)
      .map((t) => t.experiment)
    expect(experimentsInOrder).toEqual([null, "prompt-v2", "prompt-v2"])
  })

  it("holds the odd records the screens must cope with", () => {
    const details = trials.map(detailOf)
    expect(trials.filter((t) => t.cost_usd === null)).toHaveLength(1)
    expect(details.filter((d) => d.trace.length === 0)).toHaveLength(1)
    expect(details.filter((d) => d.run.timed_out)).toHaveLength(1)
    for (const trial of trials) {
      const { run, trace } = detailOf(trial)
      const gaps = []
      if (trace.length === 0) gaps.push("no steps recorded")
      if (run.timed_out) gaps.push("run stopped at its timeout")
      expect(trial.record_gaps).toEqual(gaps)
    }

    const undecided = summary.uncertain_trials.map((t) => t.trial_id)
    const stale = summary.stale_trials.map((t) => t.trial_id)
    expect(undecided).toHaveLength(11)
    expect(stale.some((id) => undecided.includes(id))).toBe(true)
    expect(stale.some((id) => !undecided.includes(id))).toBe(true)
  })

  it("gives failed and undecided trials 10 to 40 tool events", () => {
    for (const trial of trials.filter((t) => t.verdict !== "pass")) {
      const toolEvents = detailOf(trial).trace.filter(
        (e) => e.type === "tool_call" || e.type === "tool_result"
      )
      expect(toolEvents.length).toBeGreaterThanOrEqual(10)
      expect(toolEvents.length).toBeLessThanOrEqual(40)
    }
  })
})

describe("fixture definition", () => {
  const definition = fixtureDefinition("my-coding-eval")!

  it("defines what the trials ran", () => {
    expect(definition.tasks.map((task) => task.name)).toEqual(summary.tasks)
    expect(definition.configs).toEqual(Object.keys(summary.configs).sort())
    const [grader] = definition.graders
    expect(grader.name).toBe(definition.default_grader)
    const graded = detailOf(trials[0]).grade?.checks.map((check) => check.name)
    expect(grader.checks.map((check) => check.name)).toEqual(graded)
  })

  it("has hidden tests on two tasks, as their trials record", () => {
    const hidden = definition.tasks.filter((task) => task.has_hidden_tests)
    expect(hidden).toHaveLength(2)
    for (const task of definition.tasks) {
      const [trial] = fixtureTrials({ task: task.name })
      const { overlay } = detailOf(trial).run.task_snapshot
      expect(overlay !== null).toBe(task.has_hidden_tests)
    }
  })
})

describe("fixture filters", () => {
  it("includes a trial that started at since and leaves out one at until", () => {
    const [last, , , earlier] = trials
    const range = { since: earlier.started_at, until: last.started_at }
    expect(fixtureTrials(range)).toEqual(trials.slice(1, 4))
    const counted = Object.values(fixtureSummary(range).configs).map(
      (config) => config.counts.pass + config.counts.fail
    )
    const decided = trials.slice(1, 4).filter((t) => t.verdict !== "uncertain")
    expect(counted.reduce((a, b) => a + b, 0)).toBe(decided.length)
  })

  it("narrows the summary and the trial list to the same trials", () => {
    const { batch_id, agent_id } = trials[0]
    const filters = { batch: batch_id ?? "", agent: agent_id }
    const listed = fixtureTrials(filters)
    const counted = Object.values(fixtureSummary(filters).configs).flatMap(
      (config) => Object.values(config.batches)
    )
    expect(listed.length).toBeGreaterThan(0)
    expect(listed.length).toBeLessThan(trials.length)
    expect(counted.reduce((a, b) => a + b, 0)).toBe(listed.length)
  })

  it("combines task, config, verdict and status", () => {
    const failed = fixtureTrials({ verdict: "fail", status: "agent_error" })
    expect(failed).toHaveLength(1)
    const { task, config_slug } = failed[0]
    expect(fixtureTrials({ task, config: config_slug })).toHaveLength(5)
  })
})
