import { expect, it } from "vitest"

import type { Agent } from "@/lib/data/agents"

import { matchesQuery } from "./matchesQuery"

const agent: Agent = {
  agentId: "a1b2c3d4e5f6",
  program: "claude-code",
  version: "2.1.0",
  model: "Opus-5",
  configs: ["baseline", "with-docs"],
  trials: 3,
  passRate: 1,
}

it.each(["claude", "2.1", "opus", "with-doc", "c3d4"])(
  "matches '%s' in one of the agent's fields",
  (query) => {
    expect(matchesQuery(agent, query)).toBe(true)
  }
)

it("ignores case on both sides", () => {
  expect(matchesQuery(agent, "CLAUDE")).toBe(true)
  expect(matchesQuery(agent, "opus-5")).toBe(true)
})

it("matches every agent with an empty query, one with nothing recorded too", () => {
  const unknown = { ...agent, program: null, version: null, model: null }
  expect(matchesQuery(unknown, "")).toBe(true)
  expect(matchesQuery(unknown, "  ")).toBe(true)
})

it("does not match across two fields", () => {
  expect(matchesQuery(agent, "claude-code 2.1")).toBe(false)
})
