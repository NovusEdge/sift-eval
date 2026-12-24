import { expect, test } from "vitest"

import { readoutLeft } from "./readoutLeft"

const area = { left: 240, right: 1432 }

test("goes to the other side of the point when the preferred side has no room", () => {
  const panel = { panelWidth: 300, area }
  const at = (pointX: number, prefersLeft: boolean) =>
    readoutLeft({ ...panel, pointX, prefersLeft })
  // A panel left of its point ends before it; one right of it starts after it.
  expect(at(700, true)).toBeLessThan(700 - panel.panelWidth)
  expect(at(500, true)).toBeGreaterThan(500)
  expect(at(700, false)).toBeGreaterThan(700)
  expect(at(1200, false)).toBeLessThan(1200 - panel.panelWidth)
})

test("stays in the area when neither side has room", () => {
  const panel = { panelWidth: 180, area: { left: 300, right: 500 } }
  expect(readoutLeft({ ...panel, pointX: 420, prefersLeft: true })).toBe(300)
  expect(readoutLeft({ ...panel, pointX: 380, prefersLeft: false })).toBe(320)
})
