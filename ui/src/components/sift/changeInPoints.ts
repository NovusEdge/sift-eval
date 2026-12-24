/**
 * Points of change between two rates, as the difference of the two printed percentages, so
 * that "67%, up 34 from 33%" adds up.
 */
export function changeInPoints(rate: number, previousRate: number): number {
  // Each rounded as `formatPercent` rounds it.
  return Math.round(rate * 100) - Math.round(previousRate * 100)
}
