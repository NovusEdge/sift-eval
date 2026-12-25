import { describe, expect, it } from "vitest"

import type { VerdictChange } from "@/lib/api"

import {
  gradedAgain,
  notKnownText,
  regradeStanding,
  regradeSummary,
  trialsTried,
  wrongSigns,
} from "./regrade"
import { revision } from "./testProposal"

const change = (before: string, after: string): VerdictChange => ({
  task: "t",
  config_slug: "c",
  trial_id: "i",
  before,
  after,
})

describe("regradeSummary", () => {
  const preview = revision().preview
  const expecting = {
    ...preview,
    compared: 399,
    changes: [change("pass", "fail")],
  }

  it("sets what happened beside what the preview said", () => {
    const done = {
      trials: 399,
      remaining: 0,
      changes: [change("pass", "fail")],
    }
    expect(regradeSummary(done, expecting)).toEqual({
      lead: "1 trial went from pass to fail.",
      basis:
        "All 399 trials are graded again. The preview expected 1 from pass to fail.",
    })
  })

  it("gives the expected number for the direction that happened", () => {
    const fixes = [change("fail", "pass"), change("fail", "pass")]
    const done = { trials: 10, remaining: 0, changes: fixes }
    const told = { ...preview, compared: 10, changes: fixes }
    expect(regradeSummary(done, told).basis).toBe(
      "All 10 trials are graded again. The preview expected 2 from fail to pass."
    )
  })

  it("says so far while trials remain", () => {
    const running = { trials: 399, remaining: 9, changes: [] }
    expect(regradeSummary(running, expecting).lead).toBe(
      "No trial changed between pass and fail so far."
    )
  })

  it("claims no expectation without a preview", () => {
    const done = { trials: 2, remaining: 0, changes: [] }
    expect(
      regradeSummary(done, { ...preview, not_possible: "a command" }).basis
    ).toBe("All 2 trials are graded again.")
  })
})

describe("an unreadable grade", () => {
  const scope = { trials: null, commands: [], judge_checks: [] }

  it("is not told as a grader that changed", () => {
    expect(gradedAgain(null)).toBe("not known: a saved grade cannot be read")
    expect(regradeStanding(scope).title).toBe("A saved grade cannot be read")
    expect(regradeStanding(null).title).toBe(
      "The grader or a file it uses has changed again since"
    )
  })
})

describe("regradeStanding", () => {
  const scope = { trials: 0, commands: [], judge_checks: [] }

  it("offers no command once every saved trial is graded", () => {
    expect(regradeStanding(scope)).toEqual({
      title: "The saved trials are graded again",
      offersCommand: false,
    })
    expect(regradeStanding({ ...scope, trials: 3 })).toMatchObject({
      offersCommand: true,
    })
  })
})

describe("wrongSigns", () => {
  it("counts wrong examples and tasks whose passes all fail", () => {
    const example = {
      check: "c",
      config_slug: "s",
      task: "t",
      trial_id: "i",
      dropped: false,
      expected: "pass" as const,
      verdict: "fail",
      notes: "",
      reviews: {},
      why: "",
    }
    const count = {
      check: "c",
      trials: 3,
      fails: 3,
      no_answer: 0,
      passing: 3,
      passing_failed: 3,
    }
    const shown = revision({
      look_at: ["a", "b"],
      examples: [
        { ...example, outcome: "wrong" },
        { ...example, outcome: "right" },
        { ...example, outcome: "wrong", dropped: true },
      ],
      evidence: {
        ...revision().evidence,
        per_task: [
          { ...count, task: "x" },
          { ...count, task: "y", passing_failed: 1 },
        ],
      },
    })
    expect(wrongSigns(shown)).toEqual({
      title: "2 signs that this check is wrong",
      text: "It answers 1 of the agent's 2 examples wrong, and fails every passing trial of 1 task.",
    })
  })

  it("says nothing when nothing points to a wrong check", () => {
    expect(wrongSigns(revision())).toBeNull()
  })
})

describe("the try step", () => {
  const scope = {
    trials: 9,
    commands: [{ check: "strict-lint", command: "ruff" }],
    judge_checks: [],
  }
  const unrun = revision({
    evidence: { ...revision().evidence, not_run: { "strict-lint": "command" } },
  })

  it("names the check that was not run and why", () => {
    expect(notKnownText(unrun, scope)).toBe(
      "The check strict-lint runs a command, and sift runs no command from a proposal before you allow it."
    )
  })

  it("speaks of a model for a judge", () => {
    const judged = {
      ...scope,
      commands: [],
      judge_checks: [
        {
          check: "strict-lint",
          provider: "p",
          model: "m",
          endpoint: null,
        },
      ],
    }
    expect(notKnownText(unrun, judged)).toContain("calls a model")
  })

  it("splits the trials only when the parts add up", () => {
    expect(trialsTried(1, unrun)).toBe("1")
    const picks = [{ task: "t", config_slug: "s", trial_id: "i" }]
    const tests = revision({
      hidden_tests: { task: "t", grader: "default", has_known_good: false },
      evidence: { ...revision().evidence, picks },
    })
    expect(trialsTried(2, tests)).toBe(
      "2: one where nothing was done, and 1 that sift picked"
    )
    expect(trialsTried(3, tests)).toBe("3")
  })
})
