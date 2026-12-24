import { describe, expect, it } from "vitest"

import { type Filters, readFilters, writeFilters } from "./filters"
import { matchRoute, trialPath } from "./route"

describe("matchRoute", () => {
  it("matches a screen with or without a trailing slash", () => {
    expect(matchRoute("/")).toEqual({ screen: "overview" })
    expect(matchRoute("/failures")).toEqual({ screen: "failures" })
    expect(matchRoute("/failures/")).toEqual({ screen: "failures" })
  })

  it("reads back a trial path whose names need escaping", () => {
    const path = trialPath("api/fix 100%", "default@gpt-5", "20261221-01")
    expect(matchRoute(path)).toEqual({
      screen: "trial",
      task: "api/fix 100%",
      configSlug: "default@gpt-5",
      trialId: "20261221-01",
    })
  })

  it.each([
    "/undecided",
    "/failures/trial/task/config",
    "/failures/trial/a/b/c/d",
    "/failures/trial/100%/b/c",
  ])("does not match %s", (path) => {
    expect(matchRoute(path)).toEqual({ screen: "not-found" })
  })
})

describe("filters in the query", () => {
  const all: Filters = {
    experiment: "prompt & v2",
    batch: "20261221-100000",
    agent: "a1b2c3d4e5f6",
    config: "default@gpt-5",
    task: "fix/login",
    from: "2026-12-01",
    to: "2026-12-21",
  }

  it("reads back what it wrote", () => {
    expect(readFilters(writeFilters("", all))).toEqual(all)
  })

  it("keeps parameters that are not filters when filters change or clear", () => {
    const search = writeFilters("?fixtures=1&task=old", { batch: "b1" })
    expect(search).toBe("?fixtures=1&batch=b1")
    expect(writeFilters(search, {})).toBe("?fixtures=1")
  })
})
