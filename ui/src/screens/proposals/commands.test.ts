import { describe, expect, it } from "vitest"

import { connectCommands, graderToName, regradeCommand } from "./commands"

describe("connectCommands", () => {
  it("quotes a path with a space", () => {
    expect(connectCommands("/a b/evals")).toEqual([
      "claude mcp add sift -- sift mcp '/a b/evals'",
      "codex mcp add sift -- sift mcp '/a b/evals'",
      "opencode mcp add sift -- sift mcp '/a b/evals'",
    ])
  })
})

describe("regradeCommand", () => {
  it("quotes what the shell would split or expand", () => {
    expect(regradeCommand("/home/a/R&D/$x/it's", "my grader")).toBe(
      "sift grade '/home/a/R&D/$x/it'\\''s' --regrade -g 'my grader'"
    )
    expect(regradeCommand("C:\\R&D\\evals", "my grader")).toBe(
      'sift grade "C:\\R&D\\evals" --regrade -g "my grader"'
    )
    expect(regradeCommand("/home/a/caf\u00e9/e-1_v.2", "strict")).toBe(
      "sift grade /home/a/caf\u00e9/e-1_v.2 --regrade -g strict"
    )
  })
})

describe("graderToName", () => {
  it("leaves it out only where no other grader can be picked", () => {
    expect(graderToName("strict", "default")).toBe("strict")
    expect(graderToName("default", "default")).toBeUndefined()
    expect(graderToName("default", "strict")).toBe("default")
  })

  it("gives no grader for one that does not load", () => {
    expect(graderToName(null, "default")).toBeNull()
  })
})
