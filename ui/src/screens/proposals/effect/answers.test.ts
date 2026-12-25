import { describe, expect, it } from "vitest"

import type { ProposalEvidence } from "@/lib/api"

import { pickSentences } from "./answers"

const pick = (task: string) => ({ task, config_slug: "c", trial_id: "t" })

const answer = (
  task: string,
  verdict: string,
  { check = "rules", cut_off = false } = {}
) => ({ ...pick(task), check, verdict, notes: "", cut_off })

const evidence = (answers: ProposalEvidence["answers"]): ProposalEvidence => ({
  new_checks: [],
  answers,
  per_task: [],
  picks: [pick("a"), pick("b")],
  not_run: {},
  not_reached: 0,
})

describe("pickSentences", () => {
  it("says one answer for all when the picks agree", () => {
    const [sentence] = pickSentences(
      evidence([answer("a", "fail"), answer("b", "fail")])
    )
    expect(sentence.verdictForAll).toBe("fail")
    expect(sentence.picks.map((p) => p.task)).toEqual(["a", "b"])
  })

  it("has no shared answer when they differ or one is cut off", () => {
    const differ = evidence([answer("a", "fail"), answer("b", "pass")])
    expect(pickSentences(differ)[0].verdictForAll).toBeNull()
    const cutOff = evidence([
      answer("a", "fail"),
      answer("b", "fail", { cut_off: true }),
    ])
    expect(pickSentences(cutOff)[0].verdictForAll).toBeNull()
  })

  it("keeps the checks apart and leaves out answers on other trials", () => {
    const sentences = pickSentences(
      evidence([
        answer("a", "fail"),
        answer("a", "pass", { check: "other" }),
        answer("z", "pass"),
      ])
    )
    expect(sentences.map((s) => [s.check, s.picks.length])).toEqual([
      ["rules", 1],
      ["other", 1],
    ])
  })
})
