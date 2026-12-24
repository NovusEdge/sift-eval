import { expect, test } from "vitest"

import type { TrialListItem } from "@/lib/api"

import { detailBeside, findingCounts } from "./findingCounts"

const trials = (...verdicts: TrialListItem["verdict"][]) =>
  verdicts.map((verdict) => ({ verdict }) as TrialListItem)

test("a finding's count is passes over graded trials", () => {
  const counts = findingCounts(
    trials("pass", "fail", "fail", "uncertain", "ungraded", "error")
  )
  expect(counts).toMatchObject({
    passed: 1,
    failed: 2,
    undecided: 1,
    graded: 4,
  })
  expect(counts.said).toBe("1 of 4 passed")
})

test("with nothing graded the count says how many have no verdict", () => {
  expect(findingCounts(trials("ungraded", "error")).said).toBe("2 no verdict")
})

test("the detail drops the count the bar already says and keeps the rest", () => {
  expect(detailBeside("19 of 40 passed", "19 of 40 passed")).toBe("")
  expect(
    detailBeside(
      "0 of 6 passed, 20 of 34 under the other configs",
      "0 of 6 passed"
    )
  ).toBe("20 of 34 under the other configs")
  expect(detailBeside("9 of 9 trials, 9 infra errors", "9 no verdict")).toBe(
    "9 of 9 trials, 9 infra errors"
  )
})
