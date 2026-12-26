import { describe, expect, it } from "vitest"

import type { TrialListItem } from "@/lib/api"

import {
  canvasCardPick,
  canvasStagePick,
  type Chosen,
  countPick,
  joinLines,
  linePick,
  MOST_PICKS,
  picksToSend,
  promptPick,
  shownDetail,
  textPick,
  toggled,
  trialGroupPick,
  trialKey,
  trialsPick,
  wholeCanvasPick,
} from "./picks"

const trial = (
  trial_id: string,
  verdict: TrialListItem["verdict"],
  reason: string | null = null
) =>
  ({
    task: "patch-item",
    config_slug: "codex-low",
    trial_id,
    verdict,
    reason,
  }) as TrialListItem

const three = [
  trial("t-94b6b6", "pass"),
  trial("t-1c07de", "pass"),
  trial("t-e2a915", "fail", "docs"),
]

const chosen = (changes: Partial<Chosen> = {}): Chosen => ({
  id: "cell:patch-item/codex-low",
  pick: trialsPick(three),
  marks: ["cell:patch-item/codex-low"],
  leftOut: [],
  address: "/e/shop/failures",
  ...changes,
})

const known = new Set(three.map(trialKey))

describe("canvas picks", () => {
  it("a canvas card goes to the agent as the person's words", () => {
    const pick = canvasCardPick({
      id: "c-1",
      kind: "task",
      title: "rate limit",
      text: "429 after 10",
    })
    expect(pick).toMatchObject({
      kind: "canvas",
      name: "c-1",
      title: "Card: rate limit",
      text: "rate limit\n\n429 after 10",
    })
  })

  it("the whole canvas is one pick that points at read_eval", () => {
    const doc = { cards: [{ kind: "task", title: "", text: "" }], links: [] }
    expect(wholeCanvasPick(doc).detail).toContain("read_eval")
    expect(wholeCanvasPick(doc).title).toBe("canvas 1 card")
  })

  it("a stage pick names the stage", () => {
    expect(canvasStagePick("check guard", "guard")).toMatchObject({
      kind: "canvas",
      name: "check guard",
      title: "Stage: guard",
    })
  })
})

describe("trialsPick", () => {
  it("names the cell and carries each trial with its verdict and reason", () => {
    const pick = trialsPick(three)
    expect(pick.title).toBe("patch-item · codex-low")
    expect(pick.detail).toBe("3 trials, 2 passed")
    expect(pick.trials[2]).toEqual({
      task: "patch-item",
      config_slug: "codex-low",
      trial_id: "t-e2a915",
      verdict: "fail",
      reason: "docs",
    })
  })

  it("names a single trial by the end of its id", () => {
    const pick = trialsPick([three[2]])
    expect(pick.title).toBe("patch-item · codex-low · e2a915")
    expect(pick.detail).toBe("1 trial, failed")
  })

  it("does not call trials without a verdict failed", () => {
    const pick = trialsPick([trial("a", "ungraded"), trial("b", "fail")])
    expect(pick.detail).toBe("2 trials, none passed")
  })
})

describe("leaving trials out", () => {
  const some = chosen({ leftOut: [trialKey(three[2])] })

  it("says how many are left and how they came out", () => {
    expect(shownDetail(some, known)).toBe("2 of 3 trials, both passed")
  })

  it("sends only those left in, with the count that goes with them", () => {
    const [pick] = picksToSend([some], known)
    expect(pick.trials.map(({ trial_id }) => trial_id)).toEqual([
      "t-94b6b6",
      "t-1c07de",
    ])
    expect(pick.detail).toBe("2 of 3 trials, both passed")
  })

  it("counts trials that carry no verdict without calling them failed", () => {
    const pick = trialGroupPick("patch-item", three, "3 changed")
    const one = chosen({ pick, leftOut: [trialKey(three[0])] })
    expect(shownDetail(one, known)).toBe("2 of 3 trials")
  })

  it("keeps a detail of the page's own while every trial is in", () => {
    const pick = { ...trialsPick([three[0]]), detail: "pass expected" }
    expect(picksToSend([chosen({ pick })], known)[0].detail).toBe(
      "pass expected"
    )
  })
})

describe("trials deleted since they were picked", () => {
  it("does not send a pick with no trial left", () => {
    expect(picksToSend([chosen()], new Set())).toEqual([])
    expect(shownDetail(chosen(), new Set())).toBe("deleted, not sent")
  })

  it("sends the rest and says how many went", () => {
    const left = new Set([trialKey(three[0]), trialKey(three[1])])
    const [pick] = picksToSend([chosen()], left)
    expect(pick.trials).toHaveLength(2)
    expect(shownDetail(chosen(), left)).toBe(
      "2 of 3 trials, both passed, 1 deleted"
    )
  })

  it("takes every trial for there while the list has not loaded", () => {
    expect(picksToSend([chosen()], null)[0].trials).toHaveLength(3)
  })

  it("keeps a pick that never had trials", () => {
    const pick = countPick("check", "docs", { failed: 128 })
    expect(picksToSend([chosen({ pick })], new Set())).toEqual([pick])
  })
})

describe("text cut inside an emoji", () => {
  it("is sent without the half that is left, and with whole ones kept", () => {
    const cut = "✅ 😀 done 😀".slice(0, -1)
    const pick = { ...textPick("words", "Blind spots"), title: cut, text: cut }
    const [sent] = picksToSend([chosen({ pick })], known)
    expect(sent).toMatchObject({ title: "✅ 😀 done ", text: "✅ 😀 done " })
  })
})

describe("countPick", () => {
  it("says what the thing is and how many trials it fails", () => {
    expect(countPick("check", "docs", { failed: 128 })).toMatchObject({
      kind: "check",
      name: "docs",
      title: "docs",
      detail: "check, fails 128 trials",
    })
    expect(countPick("task", "orders", { failed: 1 }).detail).toBe(
      "task, 1 failed trial"
    )
    expect(countPick("config", "haiku").detail).toBe("config")
  })

  it("says what the warning beside it says, which an agent cannot see", () => {
    const warning = {
      reasons: [
        { reason: "undecided", count: 2 },
        { reason: "run stopped at its timeout", count: 1 },
      ],
    }
    expect(countPick("task", "discount", { warning }).detail).toBe(
      "task, warning beside its pass rate: 2 undecided, 1 run stopped at its timeout"
    )
  })
})

describe("joinLines", () => {
  const at = (number: number | null, text: string) =>
    linePick({ path: "graders/default.toml", revision: 2, number, text })

  it("makes one pick of a run, with its lines in order", () => {
    expect(joinLines([at(30, '+a = "x"'), at(31, "+b")])).toMatchObject({
      kind: "lines",
      title: "graders/default.toml, lines 30 to 31",
      detail: "revision 2",
      first_line: 30,
      last_line: 31,
      text: '+a = "x"\n+b',
    })
  })

  it("names one line as one, and a removed line without a number", () => {
    expect(joinLines([at(30, "+a")]).title).toBe(
      "graders/default.toml, line 30"
    )
    const removed = joinLines([at(null, "-a")])
    expect(removed.title).toBe("graders/default.toml, a removed line")
    expect(removed.first_line).toBeNull()
  })

  it("numbers a run by the lines that have a number", () => {
    expect(joinLines([at(null, "-a"), at(30, "+b")])).toMatchObject({
      title: "graders/default.toml, line 30",
      text: "-a\n+b",
    })
  })

  it("keeps the text within what the server takes", () => {
    const long = joinLines([at(1, "x".repeat(9_000)), at(2, "y".repeat(9_000))])
    expect(long.text!.length).toBeLessThanOrEqual(10_000)
  })
})

describe("promptPick", () => {
  it("names the task and carries its prompt, up to the most a pick holds", () => {
    expect(promptPick("list-pagination", "GET /items takes two")).toMatchObject(
      { kind: "task", name: "list-pagination", text: "GET /items takes two" }
    )
    expect(promptPick("long", "x".repeat(20_000)).text).toHaveLength(10_000)
  })
})

describe("textPick", () => {
  it("quotes the start and carries the whole text", () => {
    const words =
      "7 of 45 decided and a good deal more words after that one ends"
    const pick = textPick(words, "Blind spots")
    expect(pick.title).toBe("“7 of 45 decided and a good deal more wo…”")
    expect(pick).toMatchObject({
      kind: "text",
      detail: "text on Blind spots",
      text: words,
    })
  })
})

describe("toggled", () => {
  it("adds a pick, and takes the same one out again", () => {
    const once = toggled([], chosen())
    expect(once).toHaveLength(1)
    expect(toggled(once, chosen())).toEqual([])
  })

  it("takes a run of lines out by any one of them", () => {
    const run = chosen({ id: "lines:3-5", marks: ["l:3", "l:4", "l:5"] })
    const line = chosen({ id: "lines:4", marks: ["l:4"] })
    expect(toggled([run], line)).toEqual([])
  })

  it("adds no more than the server takes", () => {
    const full = Array.from({ length: MOST_PICKS }, (_, index) =>
      chosen({ id: `${index}`, marks: [`${index}`] })
    )
    expect(toggled(full, chosen())).toBe(full)
  })
})
