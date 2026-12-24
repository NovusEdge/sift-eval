import { describe, expect, it } from "vitest"

import { groupAfterKey, groupDots } from "./groupDots"
import type { ScatterDot } from "./ScatterDots"

const dot = (
  config: string,
  x: number,
  y: number,
  color: ScatterDot["color"] = "silver"
): ScatterDot => ({ config, color, x, y })

describe("groupDots", () => {
  it("puts dots with the same two values in one group and leaves the others alone", () => {
    const groups = groupDots([
      dot("a", 15, 0),
      dot("b", 15, 1),
      dot("c", 15, 0),
      dot("d", 14, 0),
    ])
    expect(
      groups.map(({ id, dots }) => [id, dots.map(({ config }) => config)])
    ).toEqual([
      ["a", ["a", "c"]],
      ["b", ["b"]],
      ["d", ["d"]],
    ])
  })

  it("takes two sums of the same fractions as equal", () => {
    expect(groupDots([dot("a", 1, 0.1 + 0.2), dot("b", 1, 0.3)])).toHaveLength(
      1
    )
  })

  it("keeps the accent of a dot that shares its place", () => {
    const [group] = groupDots([dot("a", 1, 1), dot("lead", 1, 1, "accent")])
    expect(group.color).toBe("accent")
  })
})

describe("groupAfterKey", () => {
  const groups = groupDots([
    dot("middle", 2, 9),
    dot("left", 1, 5),
    dot("above middle", 2, 10),
    dot("right", 3, 1),
  ])
  const pathOf = (start: string, key: string) => {
    const path = [start]
    for (;;) {
      const next = groupAfterKey(groups, path[path.length - 1], key)
      if (next === null) return path
      path.push(next)
    }
  }

  it("reaches every group with either pair of arrows", () => {
    expect(pathOf("left", "ArrowRight")).toEqual([
      "left",
      "middle",
      "above middle",
      "right",
    ])
    expect(pathOf("right", "ArrowUp")).toEqual([
      "right",
      "left",
      "middle",
      "above middle",
    ])
  })

  it("leaves other keys alone", () => {
    expect(groupAfterKey(groups, "left", "Tab")).toBeNull()
  })
})
