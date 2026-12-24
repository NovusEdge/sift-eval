import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import type { ScatterDot } from "@/components/sift/charts/ScatterDots"
import {
  TIME_RANGES,
  type TimeRangeId,
} from "@/components/sift/charts/timeRange"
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
  /** About `passRate`, over every trial given. */
  warning: Warning | null
  /** Null without a graded batch and a graded one before it. */
  lastBatch: LastBatch | null
}

/**
 * The config's last graded batch among the trials given, against the batch before it. A
 * newer batch whose trials all errored has no pass rate and is passed over.
 */
export type LastBatch = {
  rate: number
  previousRate: number
  batch: Batch
  previous: Batch
  /** About the change between the two rates. */
  warning: Warning | null
}

export type Warning = {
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
  const shakyIds = shakyTrialIds(summary)
  return [...groupBy(trials, (trial) => trial.config_slug)]
    .map(([config, own]) => {
      const passRate = passRateRange(own, shakyIds)
      const mark =
        passRate &&
        trustMark({
          range: passRate,
          trials: own,
          threshold,
          comparedWith: null,
        })
      const count = (verdict: TrialListItem["verdict"]) =>
        own.filter((trial) => trial.verdict === verdict).length
      return {
        config,
        averageCostUsd: averageCost(own),
        passRate,
        passed: count("pass"),
        undecided: count("uncertain"),
        failed: count("fail"),
        warning: mark && warningOver(own, summary),
        lastBatch: lastBatchOf(config, own, baselineBatches, summary),
      }
    })
    .sort(byConfig)
}

const byConfig = (a: { config: string }, b: { config: string }) =>
  a.config < b.config ? -1 : 1

function lastBatchOf(
  config: string,
  own: readonly TrialListItem[],
  baselineBatches: readonly Batch[],
  summary: ShakyTrials
): LastBatch | null {
  const batch = groupByBatch(own.filter(isGraded)).findLast(
    ({ id }) => id !== UNTRACKED
  )
  const before = batch && previousBatch(baselineBatches, batch.id, config)
  if (!batch || !before) return null
  const previous = {
    ...before,
    trials: before.trials.filter((trial) => trial.config_slug === config),
  }
  const range = passRateRange(batch.trials, shakyTrialIds(summary))
  const previousRate = suitePassRate(previous.trials)
  if (range === null || previousRate === null) return null
  return {
    rate: range.rate,
    previousRate,
    batch,
    previous,
    warning: changeWarning(batch, range, previous, previousRate, summary),
  }
}

function changeWarning(
  batch: Batch,
  range: PassRateRange,
  previous: Batch,
  previousRate: number,
  summary: ShakyTrials
): Warning | null {
  const mark = trustMark({
    range,
    trials: batch.trials,
    // A wide range alone does not change which way the arrow points.
    threshold: Infinity,
    comparedWith: previousRate,
  })
  const hasThinPrevious = hasTooFewTrials(previous.trials)
  if (!mark && !hasThinPrevious) return null
  const warning = warningOver(batch.trials, summary)
  if (!hasThinPrevious) return warning
  const thinPrevious = {
    reason: "graded in the batch before, too few to rely on",
    count: previous.trials.filter(isGraded).length,
  }
  return { ...warning, reasons: [...warning.reasons, thinPrevious] }
}

function warningOver(
  trials: readonly TrialListItem[],
  summary: ShakyTrials
): Warning {
  const shakyIds = shakyTrialIds(summary)
  return {
    reasons: trustReasons(trials, summary),
    shakyTrials: trials.filter((trial) => isShaky(trial, shakyIds)).length,
  }
}

/** Asks `trustMark`, so that the number of trials that is enough is stated once. */
function hasTooFewTrials(trials: readonly TrialListItem[]): boolean {
  const range = { rate: 0, low: 0, high: 0 }
  const mark = trustMark({ range, trials, threshold: 0, comparedWith: null })
  return mark === "few-trials"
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
 * A chart style for each shown config, by name, with the accent on the lead. Styles come from
 * every trial of the eval, so a filter recolours a config in one case only: when it hides the
 * lead, the best config left takes the accent.
 */
export function seriesStyles(
  evalTrials: readonly TrialListItem[],
  shownConfigs: ReadonlySet<string>
): ChartSeries[] {
  const configs = [...groupBy(evalTrials, (trial) => trial.config_slug)]
    .map(([config, trials]) => ({ config, trials }))
    .sort(byConfig)
  const shown = configs.filter(({ config }) => shownConfigs.has(config))
  const evalLead = leadOf(configs)
  const shownLead = leadOf(shown)
  const others = configs.filter(({ config }) => config !== evalLead)
  return shown.map(({ config }) => {
    if (config === shownLead) return { config, color: "accent" }
    const position = others.findIndex((other) => other.config === config)
    return { config, ...OTHER_STYLES[position % OTHER_STYLES.length] }
  })
}

/**
 * The config with the highest pass rate, the first of them on a tie. One with too few trials
 * to rely on leads only when every config has too few.
 */
function leadOf(
  configs: { config: string; trials: TrialListItem[] }[]
): string | undefined {
  const reliable = configs.filter(({ trials }) => !hasTooFewTrials(trials))
  const rated = (reliable.length > 0 ? reliable : configs).map(
    ({ config, trials }) => ({ config, rate: suitePassRate(trials) ?? -1 })
  )
  const highest = Math.max(...rated.map(({ rate }) => rate))
  return rated.find(({ rate }) => rate === highest)?.config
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

const DAY_MS = 24 * 60 * 60 * 1000

/**
 * The `from` filter that stands for a dialog's time range over these trials, or undefined at
 * "all". A `from` already set stays when it is the later one, since the trials start there.
 */
export function rangeStartDay(
  trials: readonly TrialListItem[],
  rangeId: TimeRangeId,
  from: string | undefined
): string | undefined {
  const days = TIME_RANGES.find(({ id }) => id === rangeId)?.days ?? null
  if (days === null || trials.length === 0) return undefined
  const newest = Math.max(...trials.map((t) => Date.parse(t.started_at)))
  const start = new Date(newest - days * DAY_MS).toISOString()
  const startDay = start.slice(0, "YYYY-MM-DD".length)
  return from && from > startDay ? from : startDay
}
