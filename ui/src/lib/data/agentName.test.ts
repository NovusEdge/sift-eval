import { expect, it } from "vitest"

import { agentNames } from "./agentName"

it("names a known client by its program and leaves an unknown one as it is", () => {
  expect(agentNames("claude-code 2.1.355")).toEqual({
    program: "Claude Code",
    full: "Claude Code 2.1.355",
    command: "claude",
  })
  expect(agentNames("my-agent")).toEqual({
    program: "my-agent",
    full: "my-agent",
    command: "my-agent",
  })
})
