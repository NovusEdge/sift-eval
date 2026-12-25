import { expect, it } from "vitest"

import { EUR, USD } from "./data/cost"
import { parseSettings, textStore } from "./settings"

const parse = (saved: unknown) => parseSettings(JSON.stringify(saved))

it("keeps every value that can be used, the limits of the threshold included", () => {
  const saved = {
    theme: "lavender",
    mode: "light",
    regressionThreshold: 100,
    currency: { symbol: "€", rate: 0.92 },
    showProvider: true,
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

// A symbol typed by hand, from before the choice was dollars or euros, came with its own rate.
it.each(["", "kr ", 3])(
  "reads a currency symbol of '%s' as dollars",
  (symbol) => {
    expect(parse({ currency: { symbol, rate: 10.92 } }).currency).toEqual(USD)
  }
)

it("starts euros at the built-in rate when the saved one cannot be used", () => {
  expect(parse({ currency: { symbol: "€", rate: 0 } }).currency).toEqual(EUR)
})

it("reads an empty or broken store as the defaults", () => {
  for (const stored of [null, "{", "null", "[]", '{"currency":null}']) {
    expect(parseSettings(stored)).toEqual(parseSettings(null))
  }
})

it("keeps a text the browser refuses until a later one is stored", () => {
  const stored = new Map([["key", "old"]])
  let isFull = true
  const store = textStore("key", () => ({
    getItem: (key) => stored.get(key) ?? null,
    setItem: (key, text) => {
      if (isFull) throw new DOMException("full", "QuotaExceededError")
      stored.set(key, text)
    },
  }))
  expect([store.read(), store.isStored()]).toEqual(["old", true])

  store.write("refused")
  expect([store.read(), store.isStored()]).toEqual(["refused", false])

  isFull = false
  store.write("new")
  expect([stored.get("key"), store.isStored()]).toEqual(["new", true])
  stored.set("key", "from another tab")
  expect(store.read()).toBe("from another tab")
})

it("keeps the text where storage is blocked", () => {
  const store = textStore("key", () => {
    throw new DOMException("blocked", "SecurityError")
  })
  expect(store.read()).toBeNull()
  store.write("text")
  expect([store.read(), store.isStored()]).toEqual(["text", false])
})
