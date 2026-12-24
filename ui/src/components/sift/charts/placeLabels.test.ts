import { describe, expect, it } from "vitest"

import { placeLabels } from "./placeLabels"

describe("placeLabels", () => {
  // The middle is at 200, and the lowest label centre at 193.
  const plot = { left: 0, right: 400, bottom: 200 }
  const place = (...dots: [x: number, y: number][]) =>
    placeLabels(
      dots.map(([x, y]) => ({ x, y, labelWidth: 50 })),
      plot
    )
  const heights = (...dots: [x: number, y: number][]) =>
    place(...dots).map(({ y }) => y)

  it("points labels to the middle and leaves them level when nothing is close", () => {
    expect(place([100, 50], [300, 50])).toEqual([
      { x: 114, y: 50, width: 50, isLeftOfDot: false },
      { x: 286, y: 50, width: 50, isLeftOfDot: true },
    ])
  })

  it("goes left of its dot at the right edge, and narrows a label that fits on neither side", () => {
    const longLabelAt = (x: number) =>
      placeLabels([{ x, y: 50, labelWidth: 300 }], plot)[0]
    expect(longLabelAt(380)).toMatchObject({ width: 300, isLeftOfDot: true })
    expect(longLabelAt(250)).toMatchObject({ width: 236, isLeftOfDot: true })
    expect(longLabelAt(150)).toMatchObject({ width: 236, isLeftOfDot: false })
  })

  it("moves the lower of two overlapping labels, in whichever order they come", () => {
    expect(heights([100, 55], [100, 50])).toEqual([64, 50])
  })

  it("clears a label that was itself moved", () => {
    expect(heights([100, 50], [100, 52], [100, 70])).toEqual([50, 64, 78])
  })

  it("moves up at the floor, without moving a group elsewhere", () => {
    expect(heights([100, 188], [100, 190], [300, 50], [300, 55])).toEqual([
      179, 193, 50, 64,
    ])
  })

  it("swaps sides when a dot is in the way", () => {
    expect(place([100, 50], [125, 50])[0].isLeftOfDot).toBe(true)
  })

  it("keeps its side when there is no room to swap", () => {
    expect(place([30, 50], [55, 50])[0].isLeftOfDot).toBe(false)
  })
})
