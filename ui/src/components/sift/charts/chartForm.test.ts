import { describe, expect, it } from "vitest"

import type { SeriesPoint } from "@/lib/data/series"

import { chosenForm } from "./chartForm"

const points = (rate: number): SeriesPoint[] => [
  {
    batchId: "b",
    startedAt: "2026-12-24T10:00:00Z",
    configs: { a: { rate, trials: 10 } },
  },
]

describe("chosenForm", () => {
  it("follows the opening rule while nothing is stored", () => {
    expect(chosenForm(null, points(1), ["a"])).toBe("trials")
    expect(chosenForm(null, points(0.5), ["a"])).toBe("lines")
  })

  it("keeps each stored form, whatever the rule says", () => {
    for (const form of ["lines", "failures", "trials"] as const) {
      expect(chosenForm(form, points(1), ["a"])).toBe(form)
      expect(chosenForm(form, points(0.5), ["a"])).toBe(form)
    }
  })

  it("ignores a stored value that is not a form", () => {
    expect(chosenForm("bars", points(1), ["a"])).toBe("trials")
    expect(chosenForm("", points(0.5), ["a"])).toBe("lines")
  })
})
