export const MEASURES = [
  "pass-rate",
  "average-cost",
  "trials",
  "failures",
] as const
export const GROUPINGS = ["config", "task", "batch", "check", "agent"] as const
export const CHART_TYPES = [
  "line",
  "bar",
  "range",
  "scatter",
  "strip",
  "split",
  "grid",
  "radar",
] as const

export type MeasureId = (typeof MEASURES)[number]
export type Grouping = (typeof GROUPINGS)[number]
/** The groupings that are a field of a trial. A check's counts come from the summary. */
export type TrialGrouping = Exclude<Grouping, "check">
export type ChartType = (typeof CHART_TYPES)[number]

export type ChartDefinition = {
  type: ChartType
  measure: MeasureId
  grouping: Grouping
  /** The x axis of a scatter; other types have none. */
  secondMeasure?: MeasureId
  /** The columns of a grid; other types have none. */
  secondGrouping?: Grouping
}

export const MEASURE_NAMES: Record<MeasureId, string> = {
  "pass-rate": "pass rate",
  "average-cost": "average cost",
  trials: "trials",
  failures: "failures",
}

export const GROUPING_PLURALS: Record<Grouping, string> = {
  config: "configs",
  task: "tasks",
  batch: "batches",
  check: "checks",
  agent: "agents",
}

export const CHART_TYPE_NAMES: Record<ChartType, string> = {
  line: "line",
  bar: "bar",
  range: "dot with range",
  scatter: "scatter",
  strip: "strip",
  split: "split",
  grid: "grid",
  radar: "radar",
}

const CHECK_MEASURES_ONLY =
  "By check, only failures and the trials it ran on are offered"

/** Why this chart is not offered, or null when it is. */
export function unavailableReason(chart: ChartDefinition): string | null {
  const { type, measure, grouping, secondMeasure, secondGrouping } = chart
  if (grouping === "check") {
    if (!isCountedByCheck(measure)) return CHECK_MEASURES_ONLY
    if (type !== "bar" && type !== "scatter") {
      return "By check, only a bar or a scatter is offered"
    }
  }
  switch (type) {
    case "line":
      return grouping === "batch"
        ? null
        : "A line runs over time, so it needs the grouping batch"
    case "range":
      return measure === "pass-rate"
        ? null
        : "Only a pass rate has a range that shaky trials could move it in"
    case "strip":
      return measure === "average-cost"
        ? null
        : "A strip places each trial by its own cost, so it needs the measure average cost"
    case "split":
      return measure === "trials"
        ? null
        : "A split divides trials by outcome, so it needs the measure trials"
    case "scatter":
      if (!secondMeasure || secondMeasure === measure) {
        return "A scatter needs two different measures"
      }
      return grouping === "check" && !isCountedByCheck(secondMeasure)
        ? CHECK_MEASURES_ONLY
        : null
    case "grid":
      if (!secondGrouping || secondGrouping === grouping) {
        return "A grid needs two different groupings"
      }
      return secondGrouping === "check"
        ? "A grid by check is not offered"
        : null
    case "radar":
      return measure === "pass-rate" && grouping === "task"
        ? null
        : "A radar compares configs task by task, so it needs the measure pass rate and the grouping task"
    case "bar":
      return null
  }
}

const isCountedByCheck = (measure: MeasureId) =>
  measure === "trials" || measure === "failures"

/** The chart with the type, and with the second measure or grouping that type needs. */
export function withType(
  { measure, grouping, secondMeasure, secondGrouping }: ChartDefinition,
  type: ChartType
): ChartDefinition {
  const chart = { type, measure, grouping }
  const firstThatFits = (candidates: ChartDefinition[]) =>
    candidates.find((candidate) => !unavailableReason(candidate)) ?? chart
  if (type === "scatter") {
    const choices = secondMeasure ? [secondMeasure, ...MEASURES] : MEASURES
    return firstThatFits(choices.map((id) => ({ ...chart, secondMeasure: id })))
  }
  if (type === "grid") {
    const choices = secondGrouping ? [secondGrouping, ...GROUPINGS] : GROUPINGS
    return firstThatFits(
      choices.map((id) => ({ ...chart, secondGrouping: id }))
    )
  }
  return chart
}

/**
 * The chart after its measure or grouping changed: the same type where the data can still
 * fill it, else a bar.
 */
export function withFittingType(chart: ChartDefinition): ChartDefinition {
  const sameType = withType(chart, chart.type)
  return unavailableReason(sameType) ? withType(chart, "bar") : sameType
}

export function chartTitle({
  type,
  measure,
  grouping,
  secondMeasure,
  secondGrouping,
}: ChartDefinition): string {
  const name = MEASURE_NAMES[measure]
  const sentence = {
    line: `${name} over batches`,
    bar: `${name} by ${grouping}`,
    range: `${name} range by ${grouping}`,
    scatter: `${name} against ${secondMeasure && MEASURE_NAMES[secondMeasure]} by ${grouping}`,
    strip: `cost of each trial by ${grouping}`,
    split: `outcomes by ${grouping}`,
    grid: `${name} by ${grouping} and ${secondGrouping}`,
    radar: `${name} by ${grouping} for each config`,
  }[type]
  return sentence[0].toUpperCase() + sentence.slice(1)
}
