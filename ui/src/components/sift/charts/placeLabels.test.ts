import { describe, expect, it } from "vitest"

import { placeLabels } from "./placeLabels"

type Position = [x: number, y: number]

describe("placeLabels", () => {
  // The middle is at 200, and the lowest label centre at 193.
  const plot = { left: 0, right: 400, top: 0, bottom: 200 }
  const place = (...dots: Position[]) =>
    placeLabels(
      dots.map(([x, y]) => ({ x, y, labelWidth: 50 })),
      plot
    )
  const heights = (...dots: Position[]) => place(...dots).map((at) => at?.y)

  it("points labels to the middle and leaves them level when nothing is close", () => {
    expect(place([100, 50], [300, 50])).toMatchObject([
      { y: 50, isLeftOfDot: false },
      { y: 50, isLeftOfDot: true },
    ])
  })

  it("goes left of its dot at the right edge, and narrows a label that fits on neither side", () => {
    const longLabelAt = (x: number) =>
      placeLabels([{ x, y: 50, labelWidth: 300 }], plot)[0]
    expect(longLabelAt(380)).toMatchObject({ width: 300, isLeftOfDot: true })
    const onLeft = longLabelAt(250)!
    expect(onLeft.isLeftOfDot).toBe(true)
    expect(onLeft.width).toBeLessThan(300)
    expect(onLeft.x - onLeft.width).toBeGreaterThanOrEqual(plot.left)
    const onRight = longLabelAt(150)!
    expect(onRight.isLeftOfDot).toBe(false)
    expect(onRight.width).toBeLessThan(300)
    expect(onRight.x + onRight.width).toBeLessThanOrEqual(plot.right)
  })

  it("moves the lower of two overlapping labels, in whichever order they come", () => {
    expect(heights([100, 55], [100, 50])).toEqual([64, 50])
  })

  it("clears a label that was itself moved", () => {
    expect(heights([100, 50], [100, 52], [100, 70])).toEqual([50, 64, 78])
  })

  it("moves up at the floor, without moving a group elsewhere", () => {
    expect(heights([100, 188], [100, 190], [300, 50], [300, 55])).toEqual([
      176, 190, 50, 64,
    ])
  })

  it("swaps sides when a dot is in the way", () => {
    expect(place([100, 50], [125, 50])[0]?.isLeftOfDot).toBe(true)
  })

  it("moves clear of a dot in the way when there is no room to swap", () => {
    expect(place([30, 50], [55, 50])[0]).toMatchObject({
      y: 66,
      isLeftOfDot: false,
    })
  })

  it("hides a label that dots block on every side", () => {
    const column = [60, 80, 100, 120, 140].map((y): Position => [60, y])
    expect(place([30, 100], ...column)[0]).toBeNull()
  })

  it("covers no dot and no other label in a dense cluster", () => {
    const dots = Array.from({ length: 40 }, (_, i): Position => {
      const radius = 9 * Math.sqrt(i)
      return [
        200 + radius * Math.cos(i * 2.4),
        100 + radius * Math.sin(i * 2.4),
      ]
    })
    const boxes = place(...dots).flatMap((at) => {
      if (!at) return []
      const left = at.isLeftOfDot ? at.x - at.width : at.x
      return [{ left, right: left + at.width, y: at.y }]
    })
    expect(boxes.length).toBeGreaterThan(0)
    boxes.forEach((box, i) => {
      const coveredDots = dots.filter(
        ([x, y]) =>
          x + 9 > box.left && x - 9 < box.right && Math.abs(y - box.y) < 15.9
      )
      const coveredLabels = boxes.filter(
        (other, j) =>
          j !== i &&
          other.right > box.left &&
          other.left < box.right &&
          Math.abs(other.y - box.y) < 13.9
      )
      expect([...coveredDots, ...coveredLabels]).toEqual([])
    })
  })
})
