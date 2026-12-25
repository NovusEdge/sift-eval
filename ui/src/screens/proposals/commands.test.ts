import { describe, expect, it } from "vitest"

import { connectCommands, graderToName, regradeCommand } from "./commands"

describe("connectCommands", () => {
  it("quotes a path with a space", () => {
    expect(connectCommands("/a b/evals")).toEqual([
      'claude mcp add sift -- sift mcp "/a b/evals"',
      'codex mcp add sift -- sift mcp "/a b/evals"',
    ])
  })
})

describe("graderToName", () => {
  it("names the grader that the proposal changes", () => {
    const paths = ["intent.md", "graders/strict.toml"]
    expect(graderToName(paths, "default")).toBe("strict")
    expect(regradeCommand("evals/shop", "strict")).toBe(
      "sift grade evals/shop --regrade -g strict"
    )
  })

  it("leaves it out only where no other grader can be picked", () => {
    const paths = ["graders\\default.toml"]
    expect(graderToName(paths, "default")).toBeUndefined()
    expect(graderToName(paths, "strict")).toBe("default")
  })
})
