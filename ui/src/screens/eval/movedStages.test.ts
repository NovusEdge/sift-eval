import { afterEach, expect, it, vi } from "vitest"

import { movedStagesStore, parseMovedStages } from "./movedStages"

afterEach(() => vi.unstubAllGlobals())

it("keeps the stored positions and drops what is not one", () => {
  const stored = JSON.stringify({
    run: { x: 40, y: -12.5 },
    verdict: { x: "far", y: 0 },
    tasks: null,
  })
  expect(parseMovedStages(stored)).toEqual({ run: { x: 40, y: -12.5 } })
})

it("reads a missing or broken value as nothing moved", () => {
  expect(parseMovedStages(null)).toEqual({})
  expect(parseMovedStages("{run")).toEqual({})
  expect(parseMovedStages("[1, 2]")).toEqual({})
})

it("keeps a refused write for the next store of the same eval", () => {
  vi.stubGlobal("localStorage", {
    getItem: () => null,
    setItem: () => {
      throw new Error("QuotaExceededError")
    },
  })
  movedStagesStore("refused").write({ run: { x: 1, y: 2 } })
  expect(movedStagesStore("refused").read()).toEqual({ run: { x: 1, y: 2 } })
})
