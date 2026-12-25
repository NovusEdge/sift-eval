import { expect, it } from "vitest"

import type { AgentCall } from "@/lib/api"

import { agentColors, presenceOf } from "./presence"

const call = (tool: string, about: AgentCall["about"]): AgentCall => ({
  at: "2026-12-25T17:10:44Z",
  tool,
  about,
  times: 1,
  unchanged: 0,
})

it("puts a trial's reader on the trial, and near its task and config", () => {
  const reading = call("read_trial", {
    eval_name: "shop",
    task: "discount",
    config_slug: "nebius-qwen",
    trial_id: "20261224T152440Z-37821b",
    part: "log",
  })
  expect(presenceOf(reading)).toEqual({
    mark: "trial:discount/nebius-qwen/20261224T152440Z-37821b",
    proposalId: null,
    near: ["task:discount", "config:nebius-qwen"],
  })
})

it("puts a call that names one thing on that thing", () => {
  expect(presenceOf(call("read_report", { config_slug: "haiku" }))).toEqual({
    mark: "config:haiku",
    proposalId: null,
    near: [],
  })
})

it("is near both for a call that names a task and a config but no trial", () => {
  const listing = call("list_trials", {
    task: "discount",
    config_slug: "haiku",
  })
  expect(presenceOf(listing)).toEqual({
    mark: null,
    proposalId: null,
    near: ["task:discount", "config:haiku"],
  })
})

it("puts a check's reader on the check", () => {
  const reading = call("read_grader", { eval_name: "shop", grader: "docs" })
  expect(presenceOf(reading)).toEqual({
    mark: "check:docs",
    proposalId: null,
    near: [],
  })
})

it("names the proposal a call is about, and nothing for a call about no thing", () => {
  expect(
    presenceOf(call("read_proposal", { proposal_id: "p1" })).proposalId
  ).toBe("p1")
  expect(presenceOf(call("list_evals", {}))).toEqual({
    mark: null,
    proposalId: null,
    near: [],
  })
})

it("gives each agent its own colour, kept while the earlier agents stay", () => {
  const first = { id: "9-a", started_at: "2026-12-25T10:00:00Z" }
  const second = { id: "1-b", started_at: "2026-12-25T10:05:00Z" }
  const third = { id: "5-c", started_at: "2026-12-25T10:09:00Z" }
  const colors = agentColors([third, first, second])
  expect(new Set(colors.values()).size).toBe(3)
  expect(colors.get(first.id)).toBe("var(--color-accent)")
  // The last to connect leaves, and the two before it keep theirs.
  const after = agentColors([second, first])
  expect(after.get(first.id)).toBe(colors.get(first.id))
  expect(after.get(second.id)).toBe(colors.get(second.id))
})
