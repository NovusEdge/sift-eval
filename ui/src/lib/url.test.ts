import { describe, expect, it } from "vitest"

import {
  type Filters,
  NO_FILTERS,
  readFilters,
  writeFilters,
} from "./filterQuery"
import { buildUrl, findingIn, matchRoute, trialPath } from "./route"

describe("matchRoute", () => {
  it("matches a screen with or without a trailing slash", () => {
    expect(matchRoute("/")).toEqual({ screen: "overview" })
    expect(matchRoute("/failures")).toEqual({ screen: "failures" })
    expect(matchRoute("/failures/")).toEqual({ screen: "failures" })
  })

  it("tells the two tabs of Eval apart", () => {
    expect(matchRoute("/eval")).toEqual({ screen: "eval" })
    expect(matchRoute("/eval/blind-spots")).toEqual({ screen: "blind-spots" })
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
    "/no-such-screen",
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

  it("unsets one filter, or all of them, and keeps the rest of the query", () => {
    const search = "?fixtures=1&task=fix&batch=b1"
    expect(writeFilters(search, { task: undefined })).toBe(
      "?fixtures=1&batch=b1"
    )
    expect(writeFilters(search, NO_FILTERS)).toBe("?fixtures=1")
  })
})

describe("buildUrl", () => {
  const search = "?fixtures=1&batch=old&agent=a1b2c3d4e5f6"

  it("replaces a filter that was set and keeps everything else", () => {
    expect(buildUrl("/failures", search, { batch: "new" })).toBe(
      "/failures?fixtures=1&batch=new&agent=a1b2c3d4e5f6"
    )
  })

  it("carries the query along unchanged when no filter is named", () => {
    expect(buildUrl("/failures", search)).toBe(`/failures${search}`)
  })

  it("sets the finding when passed, and drops one that is not", () => {
    const withFinding = buildUrl("/trial", search, undefined, "task:a")
    expect(findingIn(withFinding.slice("/trial".length))).toBe("task:a")
    const query = withFinding.slice("/trial".length)
    expect(buildUrl("/failures", query)).toBe(`/failures${search}`)
  })
})
