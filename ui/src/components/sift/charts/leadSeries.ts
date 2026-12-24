import type { ChartSeries } from "./PassRateLine"

/**
 * The series a single figure beside the chart is about, such as the previous batch's rate:
 * the accent one, or the first when none has the accent.
 */
export const leadSeries = (
  series: readonly ChartSeries[]
): ChartSeries | undefined =>
  series.find(({ color }) => color === "accent") ?? series.at(0)
