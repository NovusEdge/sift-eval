import { describe, expect, it } from "vitest"

import type { AgentCall } from "@/lib/api"

import {
  callSentence,
  callTarget,
  connectedFor,
  foldCalls,
  quietWords,
  servesEval,
} from "./agentCalls"

const call = (
  tool: string,
  about: Record<string, string> = {},
  at = "2026-12-25T10:00:00Z"
): AgentCall => ({ at, tool, about, times: 1, unchanged: 0 })

const trial = { task: "split-routes", config_slug: "haiku", trial_id: "t1" }

describe("callSentence", () => {
  it.each([
    ["list_evals", {}, "listing evals", "Listed evals"],
    ["read_eval", {}, "reading the eval", "Read the eval"],
    ["read_report", {}, "reading the report", "Read the report"],
    [
      "read_report",
      { config_slug: "haiku" },
      "reading the report of haiku",
      "Read the report of haiku",
    ],
    ["list_trials", {}, "listing trials", "Listed trials"],
    [
      "list_trials",
      { task: "split-routes" },
      "listing trials of split-routes",
      "Listed trials of split-routes",
    ],
    [
      "read_trial",
      trial,
      "reading trial split-routes · haiku",
      "Read trial split-routes · haiku",
    ],
    ["read_trial", {}, "reading a trial", "Read a trial"],
    [
      "list_unchecked",
      { task: "orders" },
      "looking at what no check covers in orders",
      "Looked at what no check covers in orders",
    ],
    ["list_check_types", {}, "listing check types", "Listed check types"],
    ["propose_change", {}, "sending a proposal", "Sent a proposal"],
    [
      "propose_change",
      { proposal_id: "p1" },
      "sending a revision of a proposal",
      "Sent a revision of a proposal",
    ],
    ["read_proposal", {}, "reading a proposal", "Read a proposal"],
    [
      "reply_to_proposal",
      {},
      "replying to a proposal",
      "Replied to a proposal",
    ],
    [
      "try_on_examples",
      {},
      "trying the checks of a proposal",
      "Tried the checks of a proposal",
    ],
    ["regrade", {}, "regrading for a proposal", "Regraded for a proposal"],
    ["something_new", { task: "x" }, "something_new", "something_new"],
  ])("%s %o", (tool, about: Record<string, string>, present, past) => {
    expect(callSentence(call(tool, about), "present")).toBe(present)
    expect(callSentence(call(tool, about), "past")).toBe(past)
  })
})

describe("callTarget", () => {
  it("links a trial only when the whole address of it is known", () => {
    expect(callTarget(call("read_trial", trial))).toBe(
      "/trial/split-routes/haiku/t1"
    )
    expect(callTarget(call("read_trial", { task: "split-routes" }))).toBeNull()
  })

  it("links a proposal by its id, which a new one does not have yet", () => {
    expect(callTarget(call("read_proposal", { proposal_id: "p1" }))).toBe(
      "/eval/proposals/p1"
    )
    expect(callTarget(call("propose_change"))).toBeNull()
  })
})

describe("foldCalls", () => {
  it("makes one line of repeats in a row, newest first", () => {
    const calls = [
      call("read_eval", {}, "2026-12-25T10:00:00Z"),
      call("read_proposal", { proposal_id: "p1" }, "2026-12-25T10:01:00Z"),
      call("read_proposal", { proposal_id: "p1" }, "2026-12-25T10:02:00Z"),
      call("read_proposal", { proposal_id: "p2" }, "2026-12-25T10:03:00Z"),
      call("read_eval", {}, "2026-12-25T10:04:00Z"),
    ]
    expect(
      foldCalls(calls).map(({ call, times }) => [call.tool, call.at, times])
    ).toEqual([
      ["read_eval", "2026-12-25T10:04:00Z", 1],
      ["read_proposal", "2026-12-25T10:03:00Z", 1],
      ["read_proposal", "2026-12-25T10:02:00Z", 2],
      ["read_eval", "2026-12-25T10:00:00Z", 1],
    ])
  })

  it("counts every call that sift folded into an entry", () => {
    const calls = [
      { ...call("read_eval"), times: 3 },
      // A task is not in the line of this action, so the two read as one.
      { ...call("read_eval", { task: "split-routes" }), times: 229 },
      call("read_report"),
    ]
    expect(foldCalls(calls).map(({ times }) => times)).toEqual([1, 232])
  })

  it("keeps the same action on two evals apart", () => {
    const calls = [
      call("read_eval", { eval_name: "shop" }),
      call("read_eval", { eval_name: "demo" }),
    ]
    expect(foldCalls(calls)).toHaveLength(2)
  })
})

describe("servesEval", () => {
  it("takes the eval's folder or a folder above it", () => {
    expect(servesEval(["/a/evals/shop"], "/a/evals/shop")).toBe(true)
    expect(servesEval(["/a/evals"], "/a/evals/shop")).toBe(true)
    expect(servesEval(["/"], "/a/evals/shop")).toBe(true)
    expect(servesEval(["C:\\evals"], "C:\\evals\\shop")).toBe(true)
    expect(servesEval(["C:\\"], "C:\\evals\\shop")).toBe(true)
  })

  it("does not take a folder that only shares the start of its name", () => {
    expect(servesEval(["/a/eval"], "/a/evals/shop")).toBe(false)
    expect(servesEval(["/a/evals/shop/tasks"], "/a/evals/shop")).toBe(false)
  })
})

describe("quietWords", () => {
  const now = Date.parse("2026-12-25T12:00:00Z")
  it.each([
    ["2026-12-25T11:50:30Z", null],
    ["2026-12-25T11:48:00Z", "No call for 12 min"],
    ["2026-12-25T09:00:00Z", "No call for 3 h"],
    ["2026-12-23T12:00:00Z", "No call since Dec 23"],
  ])("%s", (lastCallAt, words) => {
    expect(quietWords(lastCallAt, now)).toBe(words)
  })
})

describe("connectedFor", () => {
  const now = Date.parse("2026-12-25T12:00:00Z")
  it.each([
    ["2026-12-25T11:59:30Z", "connected just now"],
    ["2026-12-25T11:59:00Z", "connected 1 minute ago"],
    ["2026-12-25T11:46:00Z", "connected 14 minutes ago"],
    ["2026-12-25T10:00:00Z", "connected 2 hours ago"],
  ])("%s", (startedAt, words) => {
    expect(connectedFor(startedAt, now)).toBe(words)
  })
})
