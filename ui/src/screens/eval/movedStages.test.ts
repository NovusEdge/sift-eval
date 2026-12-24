import { expect, it } from "vitest"

import { parseMovedStages } from "./movedStages"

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
