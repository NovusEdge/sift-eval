import { describe, expect, it } from "vitest"

import { failureLines } from "./failureLines"

const shares = (...values: number[]) =>
  new Map(values.map((share, i) => [`task-${i + 1}`, share]))

const checks = (...names: string[]) =>
  names.map((name) => ({ name, failedTrials: 1 }))

describe("failureLines", () => {
  it("counts a task as failed only when no trial of it passed", () => {
    expect(failureLines(shares(1, 1), []).tasks).toBe("passes every task")
    expect(failureLines(shares(1, 0.5), []).tasks).toBe(
      "no task fails every time"
    )
    expect(failureLines(shares(1, 0.5), checks("docs")).checks).toBe(
      "some trials fail on docs only"
    )
    expect(failureLines(shares(1, 0), checks("docs")).checks).toBe(
      "on docs only"
    )
    expect(failureLines(shares(1, 0), []).tasks).toBe("fails task-2")
    expect(failureLines(shares(0, 0, 1), []).tasks).toBe("fails task-1, task-2")
    expect(failureLines(shares(0, 0, 0, 1), []).tasks).toBe(
      "fails 3 of 4 tasks"
    )
    expect(failureLines(undefined, []).tasks).toBe("no graded trials")
  })

  it("names the checks that failed trials", () => {
    const said = (names: string[]) =>
      failureLines(undefined, checks(...names)).checks
    expect(said(["docs"])).toBe("on docs only")
    expect(said(["tests", "docs"])).toBe("on tests and docs")
    expect(said(["docs", "tests", "lint"])).toBe("on docs, tests, lint")
    expect(said(["docs", "tests", "lint", "guard"])).toBe(
      "on docs, tests, lint and 1 more"
    )
  })

  it("says nothing of checks without a failure or without counts", () => {
    const clean = [{ name: "docs", failedTrials: 0 }]
    const uncounted = [...checks("docs"), { name: "lint", failedTrials: null }]
    expect(failureLines(undefined, []).checks).toBeNull()
    expect(failureLines(undefined, clean).checks).toBeNull()
    expect(failureLines(undefined, uncounted).checks).toBeNull()
  })
})
