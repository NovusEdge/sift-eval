import { describe, expect, it } from "vitest"

import {
  type Filters,
  NO_FILTERS,
  readFilters,
  writeFilters,
} from "./filterQuery"
import {
  buildUrl,
  evalIn,
  findingIn,
  inEval,
  matchRoute,
  proposalPath,
  screenPathIn,
  trialPath,
} from "./route"

describe("an eval's part of the address", () => {
  it("keeps a screen's path inside the eval it is opened from", () => {
    const here = "/e/my%20eval/failures"
    expect(evalIn(here)).toBe("my eval")
    expect(inEval("/agents", here)).toBe("/e/my%20eval/agents")
    expect(inEval("/", here)).toBe("/e/my%20eval")
    expect(inEval(here, here)).toBe(here)
  })

  it("does not take the Eval screen for an eval's prefix", () => {
    expect(evalIn("/eval/blind-spots")).toBeNull()
    expect(screenPathIn("/eval/blind-spots")).toBe("/eval/blind-spots")
    expect(screenPathIn("/e/shop")).toBe("/")
  })
})

describe("matchRoute", () => {
  it("reads a proposal's id back from its path", () => {
    const id = "20261225T101804Z-3f9a1c"
    expect(matchRoute(proposalPath(id))).toEqual({ screen: "proposal", id })
    expect(matchRoute("/eval/proposals")).toEqual({ screen: "proposals" })
    expect(matchRoute("/eval/proposals/%")).toEqual({ screen: "not-found" })
  })

  it("matches a screen with or without a trailing slash", () => {
    expect(matchRoute("/observations")).toEqual({ screen: "observations" })
    expect(matchRoute("/observations/")).toEqual({ screen: "observations" })
  })

  it("opens Observations at the addresses of Overview and Failures", () => {
    expect(matchRoute("/")).toEqual({ screen: "observations" })
    expect(matchRoute("/failures")).toEqual({ screen: "observations" })
  })

  it("keeps the eval's table and old canvas links apart from the canvas", () => {
    expect(matchRoute("/eval")).toEqual({ screen: "eval" })
    expect(matchRoute("/eval/table")).toEqual({ screen: "eval-table" })
    expect(matchRoute("/eval/canvas")).toEqual({ screen: "eval-canvas" })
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

  it("reads a trial and its walk back from the address it built", () => {
    const address = buildUrl(
      inEval(trialPath("fix", "haiku", "t1"), "/e/shop/failures"),
      "?batch=b1",
      undefined,
      "check:lint"
    )
    const [pathname, query] = address.split("?")
    expect(matchRoute(screenPathIn(pathname))).toEqual({
      screen: "trial",
      task: "fix",
      configSlug: "haiku",
      trialId: "t1",
    })
    expect(findingIn(`?${query}`)).toBe("check:lint")
  })

  it("still opens a trial from an address of the panel", () => {
    expect(matchRoute("/failures/trial/a/b/c")).toMatchObject({ trialId: "c" })
  })

  it.each([
    "/no-such-screen",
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
