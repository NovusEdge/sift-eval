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

const GAP = 14
const LINE_HEIGHT = 14
const DOT_RADIUS = 9

type Box = { left: number; right: number; y: number }

/**
 * A place beside its dot for each label, in the order given. A label points to the middle
 * of the plot unless another dot is in the way there and not on the other side. Labels
 * that would cover each other are moved apart vertically.
 *
 * The side towards the middle always has the most room, so a label that crosses the edge
 * there fits on neither side and is narrowed.
 */
export function placeLabels(
  dots: LabelledDot[],
  plot: { left: number; right: number; bottom: number }
): LabelPlace[] {
  const boxes = dots.map((dot) => {
    const towardsMiddle = dot.x > (plot.left + plot.right) / 2
    const other = boxBeside(dot, !towardsMiddle)
    const canSwap =
      other.left >= plot.left &&
      other.right <= plot.right &&
      !coversDot(other, dot, dots)
    const isLeftOfDot =
      coversDot(boxBeside(dot, towardsMiddle), dot, dots) && canSwap
        ? !towardsMiddle
        : towardsMiddle
    const box = boxBeside(dot, isLeftOfDot)
    return {
      left: Math.max(box.left, plot.left),
      right: Math.min(box.right, plot.right),
      y: box.y,
      isLeftOfDot,
    }
  })

  const lowest = plot.bottom - LINE_HEIGHT / 2
  const movedDown = pushDown(boxes)
  // Those pushed past the floor go back to it, and push up the ones they now cover.
  const mirrored = boxes.map((box, i) => ({
    ...box,
    y: -Math.min(movedDown[i], lowest),
  }))
  const centres = pushDown(mirrored).map((y) => -y)

  return boxes.map(({ left, right, isLeftOfDot }, i) => ({
    x: isLeftOfDot ? right : left,
    y: centres[i],
    width: right - left,
    isLeftOfDot,
  }))
}

function boxBeside(
  { x, y, labelWidth }: LabelledDot,
  isLeftOfDot: boolean
): Box {
  const left = isLeftOfDot ? x - GAP - labelWidth : x + GAP
  return { left, right: left + labelWidth, y }
}

function coversDot(box: Box, own: LabelledDot, dots: LabelledDot[]): boolean {
  return dots.some(
    (dot) =>
      dot !== own &&
      dot.x + DOT_RADIUS > box.left &&
      dot.x - DOT_RADIUS < box.right &&
      Math.abs(dot.y - box.y) < DOT_RADIUS + LINE_HEIGHT / 2
  )
}

/** The vertical centres at which no two boxes cover each other, only ever moving down. */
function pushDown(boxes: Box[]): number[] {
  const centres = boxes.map(({ y }) => y)
  const placed: number[] = []
  const fromTheTop = [...boxes.keys()].sort((a, b) => boxes[a].y - boxes[b].y)
  for (const index of fromTheTop) {
    const { left, right } = boxes[index]
    // By final position, so that one pass is enough: a push cannot meet an earlier label.
    placed.sort((a, b) => centres[a] - centres[b])
    for (const other of placed) {
      const isBeside = right <= boxes[other].left || left >= boxes[other].right
      const distance = Math.abs(centres[index] - centres[other])
      if (!isBeside && distance < LINE_HEIGHT) {
        centres[index] = centres[other] + LINE_HEIGHT
      }
    }
    placed.push(index)
  }
  return centres
}
