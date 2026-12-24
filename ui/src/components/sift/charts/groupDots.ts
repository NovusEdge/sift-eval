import type { ScatterDot } from "./ScatterDots"

/** The dots with the same two values, drawn as one. */
export type DotGroup = Pick<ScatterDot, "color" | "x" | "y"> & {
  /** The first dot's `config`, which no other group has. */
  id: string
  dots: ScatterDot[]
}

/** In the order of each group's first dot. The accent, where one of the dots has it, wins. */
export function groupDots(dots: readonly ScatterDot[]): DotGroup[] {
  const groups = new Map<string, DotGroup>()
  for (const dot of dots) {
    const { config, color, x, y } = dot
    // Rates are sums of fractions, so two equal ones can differ in the last digits.
    const position = [x, y].map((value) => value.toPrecision(9)).join(" ")
    const group = groups.get(position)
    if (!group) {
      groups.set(position, { id: config, color, x, y, dots: [dot] })
      continue
    }
    group.dots.push(dot)
    if (color === "accent") group.color = color
  }
  return [...groups.values()]
}

/**
 * The group an arrow key leads to: left and right through all of them by x, up and down by
 * y, Home and End to the ends by x. Null at an end and for any other key.
 */
export function groupAfterKey(
  groups: readonly DotGroup[],
  id: string,
  key: string
): string | null {
  const byX = groups.toSorted((a, b) => a.x - b.x || a.y - b.y)
  const byY = groups.toSorted((a, b) => a.y - b.y || a.x - b.x)
  const beside = (order: DotGroup[], step: 1 | -1) =>
    order[order.findIndex((group) => group.id === id) + step]
  const next = {
    ArrowLeft: () => beside(byX, -1),
    ArrowRight: () => beside(byX, 1),
    ArrowDown: () => beside(byY, -1),
    ArrowUp: () => beside(byY, 1),
    Home: () => byX[0],
    End: () => byX.at(-1),
  }[key]
  return next?.()?.id ?? null
}
