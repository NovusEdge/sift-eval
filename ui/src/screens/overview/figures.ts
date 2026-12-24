import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import type { ScatterDot } from "@/components/sift/charts/ScatterDots"
import {
  rangeStartTime,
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
  type PassRateRange,
  passRateRange,
  type ShakyTrials,
  shakyTrialIds,
  suitePassRate,
} from "@/lib/data/passRate"
import {
  changeWarning,
  hasTooFewTrials,
  rateWarning,
  type TrustWarning,
} from "@/lib/data/trust"

export type ConfigFigures = {
  config: string
  averageCostUsd: number | null
  /** Over every trial given, or null when none was graded. */
  passRate: PassRateRange | null
  passed: number
  undecided: number
  failed: number
  /** Trials whose grading ended in an error, which are in no pass rate. */
  errored: number
  /** About `passRate`, over every trial given. */
  warning: TrustWarning | null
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
  /** About `rate`. Null when the doubt is about the change, which `changeWarning` covers. */
  rateWarning: TrustWarning | null
  /** About the change between the two rates. */
  changeWarning: TrustWarning | null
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
      const count = (verdict: TrialListItem["verdict"]) =>
        own.filter((trial) => trial.verdict === verdict).length
      return {
        config,
        averageCostUsd: averageCost(own),
        passRate: passRateRange(own, shakyIds),
        passed: count("pass"),
        undecided: count("uncertain"),
        failed: count("fail"),
        errored: count("error"),
        warning: rateWarning(own, summary, { threshold, comparedWith: null }),
        lastBatch: lastBatchOf(
          config,
          own,
          baselineBatches,
          summary,
          threshold
        ),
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
  summary: ShakyTrials,
  threshold: number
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
  const rate = suitePassRate(batch.trials)
  const previousRate = suitePassRate(previous.trials)
  if (rate === null || previousRate === null) return null
  return {
    rate,
    previousRate,
    batch,
    previous,
    rateWarning: rateWarning(batch.trials, summary, {
      threshold,
      comparedWith: previousRate,
    }),
    changeWarning: changeWarning(
      batch.trials,
      { rate: previousRate, trials: previous.trials },
      summary
    ),
  }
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
  series: readonly ChartSeries[],
  summary: ShakyTrials,
  /** A share: 5 points is 0.05. */
  threshold: number
): ScatterDot[] {
  return series.flatMap(({ config, color }) => {
    const own = trials.filter((trial) => trial.config_slug === config)
    const cost = averageCost(own)
    const rate = suitePassRate(own)
    if (cost === null || rate === null) return []
    return [
      {
        config,
        color,
        x: cost,
        y: rate,
        trials: own.filter(isGraded).length,
        warning: rateWarning(own, summary, { threshold, comparedWith: null }),
      },
    ]
  })
}

/**
 * The `from` filter that stands for a dialog's time range over these trials, or undefined at
 * "all". A `from` already set stays when it is the later one, since the trials start there.
 */
export function rangeStartDay(
  trials: readonly TrialListItem[],
  rangeId: TimeRangeId,
  from: string | undefined
): string | undefined {
  const start = rangeStartTime(trials, rangeId, (trial) => trial.started_at)
  if (start === null) return undefined
  const startDay = new Date(start).toISOString().slice(0, "YYYY-MM-DD".length)
  return from && from > startDay ? from : startDay
}
