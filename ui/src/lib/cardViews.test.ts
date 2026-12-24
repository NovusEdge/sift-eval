import { beforeEach, describe, expect, it, vi } from "vitest"

import { readCardView, writeCardView } from "./cardViews"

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
  const view = { form: "failures", configs: ["a", "b"], range: "7d" } as const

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

  it("takes the old stored form until the card has a view of its own", () => {
    saved.set("sift.passRateForm.one", "trials")
    expect(readCardView("one", "pass-rate")).toEqual({ form: "trials" })
    expect(readCardView("one", "pass-rate-cost")).toEqual({})
    writeCardView("one", "pass-rate", {})
    expect(readCardView("one", "pass-rate")).toEqual({})
  })
})
