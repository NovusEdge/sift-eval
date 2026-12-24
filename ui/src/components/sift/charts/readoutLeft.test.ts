import { expect, test } from "vitest"

import { readoutLeft } from "./readoutLeft"

const area = { left: 240, right: 1432 }

test("goes to the other side of the point when the preferred side has no room", () => {
  const panel = { panelWidth: 300, area }
  expect(readoutLeft({ ...panel, pointX: 700, prefersLeft: true })).toBe(384)
  expect(readoutLeft({ ...panel, pointX: 500, prefersLeft: true })).toBe(516)
  expect(readoutLeft({ ...panel, pointX: 700, prefersLeft: false })).toBe(716)
  expect(readoutLeft({ ...panel, pointX: 1200, prefersLeft: false })).toBe(884)
})

test("stays in the area when neither side has room", () => {
  const panel = { panelWidth: 180, area: { left: 300, right: 500 } }
  expect(readoutLeft({ ...panel, pointX: 420, prefersLeft: true })).toBe(300)
  expect(readoutLeft({ ...panel, pointX: 380, prefersLeft: false })).toBe(320)
})
