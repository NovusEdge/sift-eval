import { expect, test } from "vitest"

import { highestTopAcross, stepSides } from "./stageSides"

test("a line joins the sides of two stages that face each other", () => {
  expect(stepSides(240, 0)).toEqual(["right", "left"])
  expect(stepSides(-240, 60)).toEqual(["left", "right"])
  expect(stepSides(40, -400)).toEqual(["top", "bottom"])
})

test("a run over a span clears the stages in it and ignores the ones beside it", () => {
  const boxes = [
    { left: 0, right: 200, top: 0 },
    { left: 240, right: 440, top: -300 },
    { left: 480, right: 680, top: 50 },
    { left: 900, right: 1100, top: -900 },
  ]
  expect(highestTopAcross(boxes, 100, 580)).toBe(-300)
  expect(highestTopAcross(boxes, 580, 100)).toBe(-300)
})
