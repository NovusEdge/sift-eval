import { beforeEach, describe, expect, it, vi } from "vitest"

import { parseLayout, readCardView, writeCardView } from "./cardViews"

let saved: Map<string, string>

beforeEach(() => {
  saved = new Map()
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => saved.get(key) ?? null,
    setItem: (key: string, value: string) => saved.set(key, value),
  })
  vi.stubGlobal("window", { dispatchEvent: () => true })
  vi.stubGlobal("StorageEvent", class {})
})

describe("card views", () => {
  const view = { form: "tasks", configs: ["a", "b"], range: "7d" } as const

  it("reads back what was written, for its own eval and card only", () => {
    writeCardView("one", "pass-rate", { ...view, configs: ["a", "b"] })
    expect(readCardView("one", "pass-rate")).toEqual(view)
    expect(readCardView("two", "pass-rate")).toEqual({})
    expect(readCardView("one", "pass-rate-cost")).toEqual({})
  })

  it("ignores what does not parse or is not usable", () => {
    for (const text of ["{", "null", '"x"', '{"form":"bars","configs":[1]}']) {
      saved.set("sift.cardView.pass-rate.one", text)
      expect(readCardView("one", "pass-rate")).toEqual({})
    }
  })
})

describe("parseLayout", () => {
  const defaults = [
    { id: "a", x: 0, y: 0, w: 8, h: 8 },
    { id: "b", x: 8, y: 0, w: 4, h: 8 },
  ]

  it("takes the kept places when every card has one", () => {
    const moved = [
      { id: "b", x: 0, y: 0, w: 4, h: 8 },
      { id: "a", x: 4, y: 0, w: 8, h: 8 },
    ]
    expect(parseLayout(JSON.stringify(moved), defaults)).toEqual([
      moved[1],
      moved[0],
    ])
  })

  it("goes back to the default for anything else", () => {
    for (const text of [null, "{", "{}", '[{"id":"a","x":1}]']) {
      expect(parseLayout(text, defaults)).toBe(defaults)
    }
  })
})
