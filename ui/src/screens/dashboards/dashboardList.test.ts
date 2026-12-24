import { describe, expect, it } from "vitest"

import { coverageText, createBlocker } from "./dashboardList"
import { NO_SCOPE } from "./scope"

const CONFIGS = ["codex", "haiku", "haiku-isolated", "sonnet"]

describe("coverageText", () => {
  it("says every config where there is no scope", () => {
    expect(coverageText(undefined, CONFIGS)).toBe("every config")
  })

  it("names the text that is matched", () => {
    const scope = { ...NO_SCOPE, match: "haiku" }
    expect(coverageText(scope, CONFIGS)).toBe("2 of 4 configs: haiku")
  })

  it("names the added configs that are still covered", () => {
    const scope = {
      match: "",
      included: ["codex", "sonnet"],
      leftOut: ["sonnet"],
    }
    expect(coverageText(scope, CONFIGS)).toBe("1 of 4 configs: codex")
  })

  it("only counts where configs were just left out", () => {
    const scope = { ...NO_SCOPE, leftOut: ["codex"] }
    expect(coverageText(scope, CONFIGS)).toBe("3 of 4 configs")
  })
})

describe("createBlocker", () => {
  const family = (match: string) =>
    createBlocker({ template: "family", match }, match, CONFIGS)

  it("asks for a text that matches a config", () => {
    expect(family(" , ")).toBe("Type part of a config name")
    expect(family("opus")).toBe('No config name contains "opus"')
    expect(family("haiku")).toBeNull()
  })

  it("asks for two different configs", () => {
    const blocker = createBlocker(
      { template: "head-to-head", configs: ["haiku", "haiku"] },
      "a",
      CONFIGS
    )
    expect(blocker).toBe("Pick two different configs")
  })

  it("asks for a name", () => {
    expect(createBlocker({ template: "blank" }, "  ", CONFIGS)).toBe(
      "Type a name"
    )
  })
})
