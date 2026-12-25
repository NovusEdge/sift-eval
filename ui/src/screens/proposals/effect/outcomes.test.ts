import { describe, expect, it } from "vitest"

import type { ProposalPreview, VerdictChange } from "@/lib/api"

import { changeSentences, comparedSentence, differingGraded } from "./outcomes"

const change = (
  before: string,
  after: string,
  trial_id = "t1"
): VerdictChange => ({
  task: "split-routes",
  config_slug: "sonnet",
  trial_id,
  before,
  after,
})

const preview = (over: Partial<ProposalPreview>): ProposalPreview => ({
  compared: 0,
  per_task: [],
  changes: [],
  graded_changes: [],
  by_another_sift: 0,
  stale: 0,
  needs_skipped_check: 0,
  not_reached: 0,
  ...over,
})

describe("changeSentences", () => {
  it("counts every kind of change, pass to fail first", () => {
    const changes = [
      change("pass", "error", "a"),
      change("pass", "fail", "b"),
      change("pass", "fail", "c"),
    ]
    expect(changeSentences(changes)).toEqual([
      "2 trials go from pass to fail.",
      "1 trial goes from pass to grading error.",
    ])
  })

  it("speaks of a finished change in the past", () => {
    expect(changeSentences([change("fail", "ungraded")], "went")).toEqual([
      "1 trial went from fail to not graded.",
    ])
  })
})

describe("comparedSentence", () => {
  it("says of how many, and why the others are left out", () => {
    expect(comparedSentence(preview({ compared: 399, stale: 34 }))).toBe(
      "399 of 433 saved trials compared. The other 34 have older grades."
    )
    expect(
      comparedSentence(
        preview({
          compared: 10,
          stale: 2,
          needs_skipped_check: 1,
          not_reached: 3,
        })
      )
    ).toBe(
      "10 of 16 saved trials compared. Of the other 6, 2 have older grades, " +
        "1 needs a judge that was skipped when it was graded and " +
        "3 were not reached in time."
    )
  })

  it("has no remainder to explain when all were compared", () => {
    expect(comparedSentence(preview({ compared: 1 }))).toBe(
      "1 of 1 saved trial compared."
    )
  })
})

describe("differingGraded", () => {
  it("drops graded changes that only repeat the verdict changes", () => {
    const changes = [change("pass", "fail")]
    expect(
      differingGraded(preview({ changes, graded_changes: changes }))
    ).toEqual([])
  })

  it("keeps a graded change of a trial whose verdict stays", () => {
    const graded = change("unknown", "fail", "z")
    expect(differingGraded(preview({ graded_changes: [graded] }))).toEqual([
      graded,
    ])
  })
})
