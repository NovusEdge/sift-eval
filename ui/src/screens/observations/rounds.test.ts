import { describe, expect, it } from "vitest"

import type { Round, RoundKnownRun } from "@/lib/api"

import { flips, knownAnswers } from "./rounds"

function round(verdicts: (string | null)[], unasked: string[] = []): Round {
  return {
    number: 0,
    made_at: "2026-12-26T10:00:00Z",
    why: "t",
    proposal_id: null,
    judges: [],
    rebuilt: false,
    approximate: false,
    approximate_why: [],
    judge_checks_not_run: unasked,
    judge_calls: unasked.length,
    known_runs: [],
    trials: verdicts.map((verdict, at) => ({
      task: "t1",
      config_slug: "c",
      trial_id: `${at}`,
      verdict,
    })),
  }
}

function known(verdict: string | null, wrong: string[] | null): RoundKnownRun {
  return {
    task: "t1",
    name: "k",
    expected_verdict: "pass",
    expected_checks: {},
    verdict,
    wrong,
  }
}

describe("knownAnswers", () => {
  it("counts only settled answers, and keeps a waiting run apart from an ungraded one", () => {
    const counts = knownAnswers([
      known("pass", []),
      known("fail", ["graded fail, and pass is right"]),
      known("pass", null),
      known(null, null),
      // Could not be graded: no verdict, and still wrong.
      known(null, ["could not be graded: ValueError"]),
    ])
    expect(counts).toMatchObject({ answered: 3, waiting: 1, ungraded: 1 })
    expect(counts.wrong).toHaveLength(2)
  })
})

describe("flips", () => {
  it("counts the trials that changed between pass and fail", () => {
    const moved = flips(
      round(["fail", "pass", "pass", "uncertain", null]),
      round(["pass", "fail", "pass", "pass", "pass"])
    )
    expect(moved?.toFail.map((trial) => trial.trial_id)).toEqual(["0"])
    expect(moved?.toPass.map((trial) => trial.trial_id)).toEqual(["1"])
    expect(moved?.isPartial).toBe(false)
  })

  it("is partial when either round has an unasked judge", () => {
    const asked = round(["pass"])
    const unasked = round(["pass"], ["judge"])
    expect(flips(unasked, asked)?.isPartial).toBe(true)
    expect(flips(asked, unasked)?.isPartial).toBe(true)
  })

  it("gives no count when a side has no verdicts", () => {
    expect(flips(round(["pass"]), round([null]))).toBeNull()
  })
})
