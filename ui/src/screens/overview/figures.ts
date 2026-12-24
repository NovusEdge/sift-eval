import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import type { ScatterDot } from "@/components/sift/charts/ScatterDots"
import type { TrialListItem } from "@/lib/api"
import {
  type Batch,
  groupByBatch,
  previousBatch,
  UNTRACKED,
} from "@/lib/data/batches"
import { averageCost } from "@/lib/data/cost"
import { groupBy } from "@/lib/data/groupBy"
import {
  isGraded,
  isShaky,
  type PassRateRange,
  passRateRange,
  type ShakyTrials,
  shakyTrialIds,
  suitePassRate,
} from "@/lib/data/passRate"
import { trustMark, type TrustReason, trustReasons } from "@/lib/data/trust"

export type ConfigFigures = {
  config: string
  averageCostUsd: number | null
  /** Over every trial given, or null when none was graded. */
  passRate: PassRateRange | null
  passed: number
  undecided: number
  failed: number
  /** Null without a graded batch and a graded one before it. */
  change: LatestChange | null
  warning: Warning | null
}

/** The config's newest batch among the trials given, against the batch before it. */
export type LatestChange = {
  rate: number
  previousRate: number
  batch: Batch
  previous: Batch
  /** Whether `passRate` is this batch's rate too, with no other trial in it. */
  isWholeFigure: boolean
}

type Warning = {
  /** The number the warning is about; the counts cover the trials behind that number. */
  about: "rate" | "change"
  reasons: TrustReason[]
  shakyTrials: number
}

/**
 * What each config's tile shows, by config name. `baseline` is where previous batches come
 * from, so it holds batches that a filter keeps out of `trials`.
 */
export function figuresByConfig(
  trials: readonly TrialListItem[],
  baseline: readonly TrialListItem[],
  summary: ShakyTrials,
  /** A share: 5 points is 0.05. */
  threshold: number
): ConfigFigures[] {
  const baselineBatches = groupByBatch(baseline)
  return [...groupBy(trials, (trial) => trial.config_slug)]
    .map(([config, own]) => {
      const change = latestChange(config, own, baselineBatches)
      const count = (verdict: TrialListItem["verdict"]) =>
        own.filter((trial) => trial.verdict === verdict).length
      return {
        config,
        averageCostUsd: averageCost(own),
        passRate: passRateRange(own, shakyTrialIds(summary)),
        passed: count("pass"),
        undecided: count("uncertain"),
        failed: count("fail"),
        change,
        warning: warningFor(own, change, summary, threshold),
      }
    })
    .sort(byConfig)
}

const byConfig = (a: { config: string }, b: { config: string }) =>
  a.config < b.config ? -1 : 1

function latestChange(
  config: string,
  own: readonly TrialListItem[],
  baselineBatches: readonly Batch[]
): LatestChange | null {
  const graded = own.filter(isGraded)
  const batch = groupByBatch(graded).findLast(({ id }) => id !== UNTRACKED)
  const before = batch && previousBatch(baselineBatches, batch.id, config)
  if (!batch || !before) return null
  const previous = {
    ...before,
    trials: before.trials.filter((trial) => trial.config_slug === config),
  }
  const rate = suitePassRate(batch.trials)
  const previousRate = suitePassRate(previous.trials)
  if (rate === null || previousRate === null) return null
  const isWholeFigure = batch.trials.length === graded.length
  return { rate, previousRate, batch, previous, isWholeFigure }
}

/** One warning at most, and the change's wins: that is the conclusion a reader acts on. */
function warningFor(
  own: readonly TrialListItem[],
  change: LatestChange | null,
  summary: ShakyTrials,
  threshold: number
): Warning | null {
  const shakyIds = shakyTrialIds(summary)
  const markOn = (
    trials: readonly TrialListItem[],
    comparedWith: number | null
  ) => {
    const range = passRateRange(trials, shakyIds)
    return range && trustMark({ range, trials, threshold, comparedWith })
  }
  const warning = (
    about: Warning["about"],
    trials: readonly TrialListItem[]
  ): Warning => ({
    about,
    reasons: trustReasons(trials, summary),
    shakyTrials: trials.filter((trial) => isShaky(trial, shakyIds)).length,
  })

  const rateMark = markOn(own, null)
  if (rateMark === "few-trials") return warning("rate", own)
  if (change) {
    const changeMark = markOn(change.batch.trials, change.previousRate)
    // "rate" would be about the batch's own rate, a number the tile does not show.
    if (changeMark === "change" || changeMark === "few-trials") {
      return warning("change", change.batch.trials)
    }
  }
  return rateMark ? warning("rate", own) : null
}

const OTHER_STYLES: Omit<ChartSeries, "config">[] = [
  { color: "silver" },
  { color: "grey", isDotted: true },
  { color: "cyan" },
  { color: "pink" },
  { color: "silver", isDotted: true },
  { color: "grey" },
  { color: "cyan", isDotted: true },
  { color: "pink", isDotted: true },
]

/**
 * A chart style for each config, by name. The lead, in the accent, is the config with the
 * highest pass rate. Pass every trial of the eval, so that a filter never recolours a config.
 */
export function seriesStyles(
  evalTrials: readonly TrialListItem[]
): ChartSeries[] {
  const configs = [...groupBy(evalTrials, (trial) => trial.config_slug)]
    .map(([config, own]) => ({ config, rate: suitePassRate(own) ?? -1 }))
    .sort(byConfig)
  const highest = Math.max(...configs.map(({ rate }) => rate))
  const lead = configs.find(({ rate }) => rate === highest)?.config
  const others = configs.filter(({ config }) => config !== lead)
  return configs.map(({ config }) => {
    if (config === lead) return { config, color: "accent" }
    const position = others.findIndex((other) => other.config === config)
    return { config, ...OTHER_STYLES[position % OTHER_STYLES.length] }
  })
}

/** Pass rate against average cost. A config missing either has no dot. */
export function costDots(
  trials: readonly TrialListItem[],
  series: readonly ChartSeries[]
): ScatterDot[] {
  return series.flatMap(({ config, color }) => {
    const own = trials.filter((trial) => trial.config_slug === config)
    const cost = averageCost(own)
    const rate = suitePassRate(own)
    if (cost === null || rate === null) return []
    const graded = own.filter(isGraded).length
    return [{ config, color, x: cost, y: rate, trials: graded }]
  })
}
