const GAP = 16

/**
 * The left edge of a panel beside a point: on the preferred side if it fits in the area there,
 * else on the other side. With room on neither side it lies over the point.
 */
export function readoutLeft({
  pointX,
  panelWidth,
  prefersLeft,
  area,
}: {
  pointX: number
  panelWidth: number
  prefersLeft: boolean
  area: { left: number; right: number }
}) {
  const leftOfPoint = pointX - GAP - panelWidth
  const rightOfPoint = pointX + GAP
  const fitsLeft = leftOfPoint >= area.left
  const fitsRight = rightOfPoint + panelWidth <= area.right
  const isOnLeft = prefersLeft ? fitsLeft || !fitsRight : fitsLeft && !fitsRight

  const besidePoint = isOnLeft ? leftOfPoint : rightOfPoint
  return Math.max(area.left, Math.min(besidePoint, area.right - panelWidth))
}
