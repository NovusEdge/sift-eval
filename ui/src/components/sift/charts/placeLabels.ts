/** All in px, with y counted down from the top. */
export type LabelledDot = { x: number; y: number; labelWidth: number }

/**
 * `x` is the end of the label that faces the dot, `y` its vertical centre. `width` is less
 * than the label's own where that would cross the edge of the plot.
 */
export type LabelPlace = {
  x: number
  y: number
  width: number
  isLeftOfDot: boolean
}

type Plot = { left: number; right: number; top: number; bottom: number }
type Box = { left: number; right: number; y: number }
type Side = Box & { isLeftOfDot: boolean }
type PlacedLabel = Side & { dotY: number }

const GAP = 14
const LINE_HEIGHT = 14
const DOT_RADIUS = 9
const DOT_CLEARANCE = DOT_RADIUS + LINE_HEIGHT / 2
// Farther from its dot than this, a label reads as another dot's.
const MAX_SHIFT = 1.5 * DOT_CLEARANCE
// In px of shift: a label changes sides before it moves far enough to clear a dot.
const OTHER_SIDE_COST = LINE_HEIGHT
const SWAPPED_ORDER_COST = LINE_HEIGHT
// Positions are sums of fractions, so two that touch can come out a hair closer.
const ROUNDING = 0.01

/**
 * A place beside its dot for each label, in the order given, or null where every place
 * within reach would cover another dot or label. A label points to the middle of the plot
 * and is level with its dot, unless something is in the way there.
 */
export function placeLabels(
  dots: LabelledDot[],
  plot: Plot
): (LabelPlace | null)[] {
  const placed = new Map<LabelledDot, PlacedLabel>()
  const edgeDistance = ({ y }: LabelledDot) =>
    Math.min(y - plot.top, plot.bottom - y)
  // From the edges inwards, so that labels in the way of each other move into the plot.
  const fromTheEdges = dots.toSorted(
    (a, b) => edgeDistance(a) - edgeDistance(b)
  )
  for (const dot of fromTheEdges) {
    const others = dots.filter((other) => other !== dot)
    const label = bestPlace(dot, others, [...placed.values()], plot)
    if (label) placed.set(dot, label)
  }

  return dots.map((dot) => {
    const label = placed.get(dot)
    if (!label) return null
    const { left, right, y, isLeftOfDot } = label
    return {
      x: isLeftOfDot ? right : left,
      y,
      width: right - left,
      isLeftOfDot,
    }
  })
}

function bestPlace(
  dot: LabelledDot,
  otherDots: LabelledDot[],
  labels: PlacedLabel[],
  plot: Plot
): PlacedLabel | null {
  let best: PlacedLabel | null = null
  let lowestCost = Infinity
  sidesOf(dot, plot).forEach((side, sideIndex) => {
    const dotsBeside = otherDots.filter(
      ({ x }) => x + DOT_RADIUS > side.left && x - DOT_RADIUS < side.right
    )
    const labelsBeside = labels.filter(
      ({ left, right }) => right > side.left && left < side.right
    )
    // Level with the dot, or just clear of something that is in the way.
    const heights = [
      dot.y,
      ...dotsBeside.flatMap(({ y }) => [y + DOT_CLEARANCE, y - DOT_CLEARANCE]),
      ...labelsBeside.flatMap(({ y }) => [y + LINE_HEIGHT, y - LINE_HEIGHT]),
    ]
    for (const y of heights) {
      const shift = Math.abs(y - dot.y)
      const isFree =
        shift <= MAX_SHIFT &&
        y >= plot.top + LINE_HEIGHT / 2 &&
        y <= plot.bottom - LINE_HEIGHT / 2 &&
        dotsBeside.every((other) => isClear(y, other.y, DOT_CLEARANCE)) &&
        labelsBeside.every((other) => isClear(y, other.y, LINE_HEIGHT))
      if (!isFree) continue
      const swapsOrder = labelsBeside.some(
        (other) => (y - other.y) * (dot.y - other.dotY) < 0
      )
      const cost =
        shift +
        sideIndex * OTHER_SIDE_COST +
        (swapsOrder ? SWAPPED_ORDER_COST : 0)
      if (cost < lowestCost) {
        lowestCost = cost
        best = { ...side, y, dotY: dot.y }
      }
    }
  })
  return best
}

/**
 * Where a label can go, level with its dot, the side towards the middle first. That side
 * always has the most room, so a label that crosses the edge there fits on neither side
 * and is narrowed.
 */
function sidesOf(dot: LabelledDot, plot: Plot): Side[] {
  const isRightOfMiddle = dot.x > (plot.left + plot.right) / 2
  const inner = boxBeside(dot, isRightOfMiddle)
  const outer = boxBeside(dot, !isRightOfMiddle)
  const narrowed = {
    ...inner,
    left: Math.max(inner.left, plot.left),
    right: Math.min(inner.right, plot.right),
  }
  const outerFits = outer.left >= plot.left && outer.right <= plot.right
  return outerFits ? [narrowed, outer] : [narrowed]
}

function boxBeside(
  { x, y, labelWidth }: LabelledDot,
  isLeftOfDot: boolean
): Side {
  const left = isLeftOfDot ? x - GAP - labelWidth : x + GAP
  return { left, right: left + labelWidth, y, isLeftOfDot }
}

const isClear = (y: number, otherY: number, clearance: number) =>
  Math.abs(y - otherY) >= clearance - ROUNDING
