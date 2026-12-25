import { describe, expect, it } from "vitest"

import type { CheckResult, GradeRecord } from "@/lib/api"

import { cappedNames } from "./agentLoaded"
import {
  checkFacts,
  isChecked,
  outcomeOf,
  proofOfVerdict,
} from "./gradedVerdict"

const check = (
  name: string,
  extra: Partial<CheckResult> = {}
): CheckResult => ({
  name,
  type: "command",
  layer: "outcome",
  verdict: "fail",
  counted: true,
  notes: "",
  details: {},
  metrics: {},
  score: null,
  ...extra,
})

const grade = (
  verdict: GradeRecord["verdict"],
  graded: Record<string, unknown> | null
) => ({ verdict, graded_verdict: graded }) as unknown as GradeRecord

const graded = (verdict: string, strength: string | null) => ({
  verdict,
  grade: strength,
  outcomes: [],
})

describe("the line under the verdict", () => {
  const line = (...args: Parameters<typeof grade>) => {
    const proof = proofOfVerdict({ grade: grade(...args) })
    return proof && `${proof.word} · ${proof.gloss}`
  }

  it("names each grade", () => {
    expect(line("fail", graded("fail", "checked"))).toBe(
      "checked · from record"
    )
    expect(line("pass", graded("pass", "judged"))).toBe("judged · by check")
    expect(line("pass", graded("pass", "unobserved"))).toBe(
      "unobserved · accepted"
    )
    expect(line("error", graded("unknown", null))).toBe(
      "cannot tell · from record"
    )
  })

  it("does not lend its grade to a verdict it disagrees with", () => {
    expect(line("error", graded("fail", "judged"))).toBe("record fail · judged")
  })

  it("is absent without a graded verdict", () => {
    expect(line("pass", null)).toBeNull()
    expect(proofOfVerdict({ grade: null })).toBeNull()
  })
})

describe("a check's facts", () => {
  it("are empty only when the grade holds nothing about the check", () => {
    expect(checkFacts(grade("fail", null), check("lint"))).toEqual([])
    expect(
      checkFacts(grade("fail", null), check("lint", { score: 0 }))
    ).toEqual([["score", "0.00"]])
  })

  it("find an outcome saved without its checks by the check's name", () => {
    const old = grade("fail", {
      outcomes: [
        { name: "lint", kind: "wanted", answer: "bot", grade: "judged" },
      ],
    })
    expect(checkFacts(old, check("lint"))).toContainEqual(["answer", "broken"])
  })

  it("mark only the check that was checked, of two on one outcome", () => {
    const shared = grade("fail", {
      outcomes: [
        {
          name: "clean",
          kind: "forbidden",
          answer: "top",
          grade: "checked",
          checks: ["record", "judge"],
        },
      ],
    })
    const record = check("record", { assumptions: [] })
    const judge = check("judge")
    expect(isChecked(record, outcomeOf(shared, record))).toBe(true)
    expect(isChecked(judge, outcomeOf(shared, judge))).toBe(false)
  })
})

it("caps a long list, but never to fold away one name", () => {
  const names = (count: number) => Array.from({ length: count }, String)
  expect(cappedNames(names(113)).hidden).toBe(105)
  expect(cappedNames(names(9)).hidden).toBe(0)
})
