// Rates are fractions, so 0.605 - 0.6 can come out just under half a point.
const ROUNDING = 1e-9

/** Whole points of change between two rates; 0 when they differ by under half a point. */
export function changeInPoints(rate: number, previousRate: number): number {
  const points = (rate - previousRate) * 100
  const size = Math.round(Math.abs(points) + ROUNDING)
  return points < 0 && size > 0 ? -size : size
}
