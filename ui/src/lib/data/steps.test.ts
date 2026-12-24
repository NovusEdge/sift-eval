import { describe, expect, it } from "vitest"

import type { TraceEvent } from "../api"
import { pairSteps, stepKind } from "./steps"

const call = (id: string, name: string): TraceEvent => ({
  type: "tool_call",
  id,
  name,
  args: {},
  turn: 1,
})

const result = (id: string, output: string, is_error = false): TraceEvent => ({
  type: "tool_result",
  id,
  name: "",
  output,
  is_error,
  turn: 1,
})

describe("pairSteps", () => {
  it("pairs parallel calls by id, in the order the calls were made", () => {
    const steps = pairSteps([
      call("1", "Read"),
      call("2", "Bash"),
      { type: "message", role: "assistant", content: "hi", turn: 1 },
      result("2", "exit 1", true),
      result("1", "text"),
    ])
    expect(
      steps.map((s) => [s.call.name, s.kind, s.result?.output, s.failed])
    ).toEqual([
      ["Read", "read", "text", false],
      ["Bash", "command", "exit 1", true],
    ])
  })

  it("keeps a call that was never answered, without calling it failed", () => {
    const [step] = pairSteps([call("1", "Bash")])
    expect(step.result).toBeNull()
    expect(step.failed).toBe(false)
  })

  it("takes a result that does not say whether it failed as a success", () => {
    // A runner can write its own trace, and sift serves the lines as they are.
    const [step] = pairSteps([
      call("1", "read"),
      { type: "tool_result", id: "1", name: "read", output: "old", turn: 1 },
    ])
    expect(step.failed).toBe(false)
  })

  it("takes a call without arguments as one with none", () => {
    const [step] = pairSteps([
      { type: "tool_call", id: "1", name: "Bash", turn: 1 },
    ])
    expect(step.call).toEqual({ name: "Bash", args: {} })
  })

  it("keeps a call without a name as an unnamed step of no known kind", () => {
    const args = { command: "ls" }
    const [step] = pairSteps([{ type: "tool_call", id: "1", args, turn: 1 }])
    expect(step.call).toEqual({ name: "unnamed", args })
    expect(step.kind).toBe("other")
  })

  it("answers calls that share an id in order, and drops a result with no call", () => {
    // The trace parsers write an empty id when the agent printed none.
    const steps = pairSteps([
      call("", "Read"),
      call("", "Edit"),
      result("", "first"),
      result("", "second"),
      result("orphan", "ignored"),
    ])
    expect(steps.map((s) => s.result?.output)).toEqual(["first", "second"])
  })
})

describe("stepKind", () => {
  it("covers Claude Code, Codex and pi tool names", () => {
    const names = ["Grep", "Write", "Bash", "command_execution", "read"]
    expect(names.map(stepKind)).toEqual([
      "read",
      "edit",
      "command",
      "command",
      "read",
    ])
    expect(stepKind("WebFetch")).toBe("other")
  })
})
