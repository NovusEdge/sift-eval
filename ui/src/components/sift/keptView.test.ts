import { describe, expect, it } from "vitest"

import type { CardView } from "@/lib/cardViews"

import { isSameView, shownView, viewOf, viewToKeep } from "./keptView"

const top = ["a", "b"]
const all = ["a", "b", "c", "d"]

describe("shownView", () => {
  it("skips a kept config that is not under the filters", () => {
    expect(shownView({ configs: ["c", "gone"] }, all, top)).toMatchObject({
      view: { configs: ["c"] },
      isMissing: false,
    })
  })

  it("draws the default when no kept config is under the filters", () => {
    const { view, isMissing } = shownView({ configs: ["gone"] }, all, top)
    expect(view.configs).toBeUndefined()
    expect(isMissing).toBe(true)
  })
})

describe("isSameView", () => {
  it("sees no difference from the default in the default spelled out", () => {
    const current = viewOf({ configs: ["b", "a"], range: "all" }, top)
    expect(isSameView(viewOf({}, top), current)).toBe(true)
  })

  it("sees a change of form, configs or range", () => {
    const shown = viewOf({ form: "trials" }, top)
    const changes: CardView[] = [
      { form: "tasks" },
      { configs: ["a"] },
      { range: "7d" },
    ]
    for (const change of changes) {
      const current = viewOf({ form: "trials", ...change }, top)
      expect(isSameView(shown, current)).toBe(false)
    }
  })
})

describe("viewToKeep", () => {
  it("does not drop a hidden kept config when only the range changes", () => {
    const stored = { configs: ["c", "gone"] }
    const shown = shownView(stored, all, top).view
    const current = viewOf({ configs: ["c"], range: "30d" }, top)
    expect(viewToKeep({ stored, shown }, current)).toMatchObject({
      configs: ["c", "gone"],
      range: "30d",
    })
  })
})
