import { expect, it } from "vitest"

import { slotAngle, slotAt, WHEEL_SLOTS } from "./wheelGeometry"

it("puts the eight slots on the compass, clockwise from the top", () => {
  expect(WHEEL_SLOTS.map(slotAngle)).toEqual([
    0, 45, 90, 135, 180, 225, 270, 315,
  ])
})

it("finds the slot under a point, and none in the hub", () => {
  expect(slotAt(0, -100, 40)).toBe("N")
  expect(slotAt(100, 0, 40)).toBe("E")
  expect(slotAt(-70, 70, 40)).toBe("SW")
  expect(slotAt(10, 10, 40)).toBeNull()
  // A wedge spans 22.5 degrees each side of its middle.
  expect(
    slotAt(Math.sin(Math.PI / 9) * 100, -Math.cos(Math.PI / 9) * 100, 40)
  ).toBe("N")
})
