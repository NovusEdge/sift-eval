import { describe, expect, it } from "vitest"

import { titleAndRest } from "./cardText"

describe("titleAndRest", () => {
  it("takes the first sentence as the title", () => {
    expect(
      titleAndRest(
        "docs fails on a one-line fix, e.g. a typo. Leave those out."
      )
    ).toEqual({
      title: "docs fails on a one-line fix, e.g. a typo",
      rest: "Leave those out.",
    })
  })

  it("ends the title at a line break, and keeps a question mark", () => {
    expect(titleAndRest("Why does lint pass?\n\nIt should not.")).toEqual({
      title: "Why does lint pass?",
      rest: "It should not.",
    })
    expect(titleAndRest("no full stop here\nmore")).toEqual({
      title: "no full stop here",
      rest: "more",
    })
  })

  it("leaves nothing over for one sentence", () => {
    expect(titleAndRest("Never mind this one.")).toEqual({
      title: "Never mind this one",
      rest: "",
    })
  })
})
