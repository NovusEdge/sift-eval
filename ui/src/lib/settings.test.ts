import { expect, it } from "vitest"

import { parseSettings } from "./settings"

const DEFAULTS = {
  theme: "periwinkle",
  regressionThreshold: 5,
  currency: { symbol: "$", rate: 1 },
}
const parse = (saved: unknown) => parseSettings(JSON.stringify(saved))

it("keeps every value that can be used, the limits of the threshold included", () => {
  const saved = {
    theme: "lavender",
    regressionThreshold: 100,
    currency: { symbol: "kr ", rate: 10.92 },
  }
  expect(parse(saved)).toEqual(saved)
  expect(parse({ ...saved, regressionThreshold: 0 }).regressionThreshold).toBe(
    0
  )
})

it.each([150, -1, "7", null])("falls back from a threshold of %s", (points) => {
  const settings = parse({ regressionThreshold: points })
  expect(settings.regressionThreshold).toBe(5)
})

it.each(["", "  ", 3])(
  "falls back from a currency symbol of '%s'",
  (symbol) => {
    expect(parse({ currency: { symbol, rate: 2 } }).currency).toEqual({
      symbol: "$",
      rate: 2,
    })
  }
)

it("reads an empty or broken store as the defaults", () => {
  for (const stored of [null, "{", "null", "[]", '{"currency":null}']) {
    expect(parseSettings(stored)).toEqual(DEFAULTS)
  }
})
