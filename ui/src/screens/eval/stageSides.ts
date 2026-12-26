export type Side = "top" | "right" | "bottom" | "left"

const OPPOSITE: Record<Side, Side> = {
  top: "bottom",
  right: "left",
  bottom: "top",
  left: "right",
}

/** The id of a canvas node's connection point on one of its sides. */
export const handleId = (type: "source" | "target", side: Side) =>
  `${type} ${side}`

/**
 * The sides a line leaves one stage by and arrives at the next by, for a target whose middle
 * is `dx` across and `dy` down from the source's: the two sides that face each other.
 */
export function stepSides(
  dx: number,
  dy: number
): [leaves: Side, arrives: Side] {
  if (Math.abs(dx) >= Math.abs(dy)) {
    const leaves = dx >= 0 ? "right" : "left"
    return [leaves, OPPOSITE[leaves]]
  }
  const leaves = dy > 0 ? "bottom" : "top"
  return [leaves, OPPOSITE[leaves]]
}

export type Box = { left: number; right: number; top: number }

/**
 * The y of the highest top among the boxes that reach into the span from `from` to `to`,
 * either way round. A line across that span and above this y crosses none of them.
 */
export function highestTopAcross(
  boxes: Box[],
  from: number,
  to: number
): number {
  const [start, end] = from < to ? [from, to] : [to, from]
  const across = boxes.filter(
    ({ left, right }) => right >= start && left <= end
  )
  return Math.min(...across.map(({ top }) => top))
}
