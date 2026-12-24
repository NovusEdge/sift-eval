import { expect, it } from "vitest"

import { fixtureSummary } from "../fixtures"
import { distinctAgents } from "./agents"
import { testTrial } from "./testTrial"

it("lists each agent once with its own trials, rate and program", () => {
  const [report] = Object.values(fixtureSummary().configs)
  const agent = { program: "claude", version: "2.1.84", model: "m", trials: 9 }
  const summary = { configs: { default: { ...report, agents: { a1: agent } } } }

  const agents = distinctAgents(
    [
      testTrial({ agent_id: "a1", verdict: "pass" }),
      testTrial({ agent_id: "a2", config_slug: "fast", verdict: "fail" }),
      testTrial({ agent_id: "a1", verdict: "fail" }),
      testTrial({ agent_id: "a1", config_slug: "default@m" }),
    ],
    summary
  )

  expect(agents).toEqual([
    {
      agentId: "a1",
      program: "claude",
      version: "2.1.84",
      model: "m",
      configs: ["default", "default@m"],
      trials: 3,
      passRate: expect.closeTo(2 / 3),
    },
    {
      agentId: "a2",
      program: null,
      version: null,
      model: null,
      configs: ["fast"],
      trials: 1,
      passRate: 0,
    },
  ])
})
