import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import type { ScatterDot } from "@/components/sift/charts/ScatterDots"
import { batchLabel, formatDay } from "@/components/sift/format"
import type { CheckTally, Summary, TrialListItem } from "@/lib/api"
import { distinctAgents } from "@/lib/data/agents"
import { groupByBatch, UNTRACKED } from "@/lib/data/batches"
import { averageCost } from "@/lib/data/cost"
import { failuresGrid, type GridRow } from "@/lib/data/grid"
import { groupBy } from "@/lib/data/groupBy"
import { matchesConfig } from "@/lib/data/matchesConfig"
import { isGraded, type ShakyTrials, suitePassRate } from "@/lib/data/passRate"
import type { SeriesPoint } from "@/lib/data/series"
import { rateWarning } from "@/lib/data/trust"

import type { MeasureId, TrialGrouping } from "./chartDefinition"

/** The trials with one value of a grouping. The label is unique among its groups. */
export type TrialGroup = {
  key: string
  label: string
  trials: TrialListItem[]
}

/** What to call each agent, by id. The id is added where two would read the same. */
export function agentLabels(
  trials: readonly TrialListItem[],
  summary: Pick<Summary, "configs">
): Map<string, string> {
  return new Map(
    withUniqueLabels(
      distinctAgents(trials, summary).map(
        ({ agentId, program, version, model }) => ({
          key: agentId,
          label: [program, version, model].filter(Boolean).join(" ") || agentId,
        })
      )
    ).map(({ key, label }) => [key, label])
  )
}

function withUniqueLabels<T extends { key: string; label: string }>(
  items: T[]
): T[] {
  const sameLabel = groupBy(items, ({ label }) => label)
  return items.map((item) =>
    sameLabel.get(item.label)!.length > 1
      ? { ...item, label: `${item.label} ${item.key}` }
      : item
  )
}

/** Batches oldest first, any other grouping by name. */
export function groupTrials(
  trials: readonly TrialListItem[],
  grouping: TrialGrouping,
  agentNames: ReadonlyMap<string, string>
): TrialGroup[] {
  if (grouping === "batch") {
    return withUniqueLabels(
      groupByBatch(trials).map(({ id, startedAt, trials: own }) => ({
        key: id,
        label:
          id === UNTRACKED
            ? UNTRACKED
            : `${formatDay(startedAt)}, ${batchLabel(id)}`,
        trials: own,
      }))
    )
  }
  return [...groupBy(trials, (trial) => groupKey(trial, grouping))]
    .map(([key, own]) => ({
      key,
      label: grouping === "agent" ? (agentNames.get(key) ?? key) : key,
      trials: own,
    }))
    .sort((a, b) => a.label.localeCompare(b.label))
}

function groupKey(trial: TrialListItem, grouping: TrialGrouping): string {
  switch (grouping) {
    case "config":
      return trial.config_slug
    case "task":
      return trial.task
    case "batch":
      return trial.batch_id ?? UNTRACKED
    case "agent":
      return trial.agent_id
  }
}

/** Null when no trial says anything about it: none graded, or none with a cost. */
export function measureValue(
  trials: readonly TrialListItem[],
  measure: MeasureId
): number | null {
  switch (measure) {
    case "pass-rate":
      return suitePassRate(trials)
    case "average-cost":
      return averageCost(trials)
    case "trials":
      return trials.length
    case "failures":
      return trials.filter(({ verdict }) => verdict === "fail").length
  }
}

/** The trials a measure's value rests on. */
function countBehind(
  trials: readonly TrialListItem[],
  measure: MeasureId
): number {
  if (measure === "pass-rate") return trials.filter(isGraded).length
  if (measure === "average-cost") {
    return trials.filter(({ cost_usd }) => cost_usd !== null).length
  }
  return trials.length
}

/**
 * One point for each batch, oldest first, with each config's value of the measure under
 * `rate`. Untracked trials come from any number of runs, so they have no place in time.
 */
export function measureSeries(
  trials: readonly TrialListItem[],
  measure: MeasureId
): SeriesPoint[] {
  const tracked = trials.filter((trial) => trial.batch_id !== null)
  return groupByBatch(tracked).map((batch) => {
    const configs: SeriesPoint["configs"] = {}
    for (const [config, own] of groupBy(batch.trials, (t) => t.config_slug)) {
      const value = measureValue(own, measure)
      if (value !== null) {
        configs[config] = { rate: value, trials: countBehind(own, measure) }
      }
    }
    return { batchId: batch.id, startedAt: batch.startedAt, configs }
  })
}

/** What a pass rate's warning depends on besides its trials. */
export type TrustSettings = {
  summary: ShakyTrials
  /** A share: 5 points is 0.05. */
  threshold: number
}

/** One dot for each group that has both measures; `config` holds the group's label. */
export function measureDots(
  groups: readonly TrialGroup[],
  { x, y }: { x: MeasureId; y: MeasureId },
  colorOf: (group: TrialGroup) => ChartSeries["color"],
  { summary, threshold }: TrustSettings
): ScatterDot[] {
  const showsPassRate = x === "pass-rate" || y === "pass-rate"
  return groups.flatMap((group) => {
    const xValue = measureValue(group.trials, x)
    const yValue = measureValue(group.trials, y)
    if (xValue === null || yValue === null) return []
    return [
      {
        config: group.label,
        color: colorOf(group),
        x: xValue,
        y: yValue,
        trials: countBehind(group.trials, y),
        warning: showsPassRate
          ? rateWarning(group.trials, summary, {
              threshold,
              comparedWith: null,
            })
          : null,
      },
    ]
  })
}

export type CheckTotals = { name: string } & Pick<
  CheckTally,
  "ran" | "fail" | "uncertain"
>

/**
 * Each check's totals over the configs, the most failures first. `config` and `task` are
 * applied here because the summary endpoint has no such filters.
 */
export function checkTotals(
  summary: Pick<Summary, "configs">,
  { config, task }: { config?: string; task?: string }
): CheckTotals[] {
  const totals = new Map<string, CheckTotals>()
  for (const [slug, report] of Object.entries(summary.configs)) {
    if (!matchesConfig(slug, config)) continue
    for (const [name, check] of Object.entries(report.checks)) {
      const tally = task ? check.tasks[task] : check
      if (!tally) continue
      const total = totals.get(name) ?? { name, ran: 0, fail: 0, uncertain: 0 }
      total.ran += tally.ran
      total.fail += tally.fail
      total.uncertain += tally.uncertain
      totals.set(name, total)
    }
  }
  return [...totals.values()].sort(
    (a, b) => b.fail - a.fail || b.ran - a.ran || a.name.localeCompare(b.name)
  )
}

export type TrialGrid = {
  columns: { key: string; label: string }[]
  /**
   * The row with the lowest share of passes first. `task` holds the row's key, and a cell's
   * `config` its column's. Cells follow `columns`.
   */
  rows: (GridRow & { label: string })[]
}

/** The Failures grid with any two groupings in place of task and config. */
export function trialGrid(
  trials: readonly TrialListItem[],
  rowGrouping: TrialGrouping,
  columnGrouping: TrialGrouping,
  agentNames: ReadonlyMap<string, string>
): TrialGrid {
  const labelsOf = (grouping: TrialGrouping) =>
    new Map(
      groupTrials(trials, grouping, agentNames).map(({ key, label }) => [
        key,
        label,
      ])
    )
  const rowLabels = labelsOf(rowGrouping)
  const columnLabels = labelsOf(columnGrouping)
  const trialsById = new Map(trials.map((trial) => [trial.trial_id, trial]))

  const { configs: columnKeys, rows } = failuresGrid(
    trials.map((trial) => ({
      ...trial,
      task: groupKey(trial, rowGrouping),
      config_slug: groupKey(trial, columnGrouping),
    }))
  )
  // The labels are in reading order, where the grid sorts its columns by key.
  const columns = [...columnLabels].map(([key, label]) => ({ key, label }))
  return {
    columns,
    rows: rows.map((row) => ({
      ...row,
      label: rowLabels.get(row.task)!,
      cells: columns.map(({ key }) => {
        const cell = row.cells[columnKeys.indexOf(key)]
        const own = cell.trials.map(({ trial_id }) => trialsById.get(trial_id)!)
        return { ...cell, trials: own }
      }),
    })),
  }
}

/**
 * A lane for each mark on a line, so that marks closer than `spacing` do not cover each
 * other: 0 is the line itself, then 1 below, 1 above, 2 below. Expects positions in
 * ascending order. Where every lane is taken, a mark goes where it covers another the least.
 */
export function markLanes(
  positions: readonly number[],
  spacing: number
): number[] {
  const LANES = [0, 1, -1, 2, -2]
  const lastInLane = new Map(LANES.map((lane) => [lane, -Infinity]))
  return positions.map((position) => {
    const last = (lane: number) => lastInLane.get(lane)!
    const lane =
      LANES.find((candidate) => position - last(candidate) >= spacing) ??
      LANES.reduce((a, b) => (last(b) < last(a) ? b : a))
    lastInLane.set(lane, position)
    return lane
  })
}
