import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import type { ScatterDot } from "@/components/sift/charts/ScatterDots"
import { changeInPoints } from "@/components/sift/changeInPoints"
import { formatPercent } from "@/components/sift/format"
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
import { finishedTrials } from "@/lib/data/runProgress"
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
  /** Trials without a grade, because grading has not run or the run itself broke. */
  ungraded: number
  /** About `passRate`, over every trial given. */
  warning: TrustWarning | null
  /** Null without a graded batch and a graded one before it. */
  lastBatch: LastBatch | null
  /** Every graded trial with a batch is in one that is still running. */
  isOnlyRunning: boolean
}

/**
 * The config's last graded batch among the trials given, against the graded one before it.
 * A batch whose trials all errored has no pass rate and is passed over in both places.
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

/** The last graded batch's rate in words, against the one before it where there is one. */
export function lastBatchSentence(
  rate: number,
  previousRate: number | null
): string {
  if (previousRate === null) {
    return `First graded batch: ${formatPercent(rate)}`
  }
  const points = changeInPoints(rate, previousRate)
  if (points === 0) {
    return `${formatPercent(rate)}, the same as the batch before`
  }
  const direction = points > 0 ? "up" : "down"
  return `${formatPercent(rate)}, ${direction} ${Math.abs(points)} from ${formatPercent(previousRate)}`
}

/**
 * Each config's figures, for its table row or tile, by config name. `baseline` is where
 * previous batches come from, so it holds batches that a filter keeps out of `trials`.
 */
export function figuresByConfig(
  trials: readonly TrialListItem[],
  baseline: readonly TrialListItem[],
  summary: ShakyTrials,
  /** A share: 5 points is 0.05. */
  threshold: number,
  running: ReadonlySet<string> = new Set()
): ConfigFigures[] {
  const baselineBatches = groupByBatch(finishedTrials(baseline, running))
  const shakyIds = shakyTrialIds(summary)
  return [...groupBy(trials, (trial) => trial.config_slug)]
    .map(([config, own]) => {
      const count = (verdict: TrialListItem["verdict"]) =>
        own.filter((trial) => trial.verdict === verdict).length
      const finished = finishedTrials(own, running)
      const hasBatch = (trial: TrialListItem) =>
        isGraded(trial) && trial.batch_id !== null
      return {
        config,
        averageCostUsd: averageCost(own),
        passRate: passRateRange(own, shakyIds),
        passed: count("pass"),
        undecided: count("uncertain"),
        failed: count("fail"),
        errored: count("error"),
        ungraded: count("ungraded"),
        warning: rateWarning(own, summary, { threshold, comparedWith: null }),
        lastBatch: lastBatchOf(
          config,
          finished,
          baselineBatches,
          summary,
          threshold
        ),
        isOnlyRunning: own.some(hasBatch) && !finished.some(hasBatch),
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
  const previous = batch && previousBatch(baselineBatches, batch.id, config)
  if (!batch || !previous) return null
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

const SHAPES = ["circle", "square", "triangle", "diamond", "cross"] as const

/**
 * By rank below the lead. The hues come first: the higher a rank the denser its fill, and
 * overlapping greys cannot be told apart.
 */
const OTHER_STYLES: Pick<ChartSeries, "color" | "isDotted">[] = [
  { color: "pink" },
  { color: "cyan" },
  { color: "silver" },
  { color: "grey", isDotted: true },
  { color: "pink", isDotted: true },
  { color: "cyan", isDotted: true },
  { color: "silver", isDotted: true },
  { color: "grey" },
]

/**
 * A chart style for each shown config, in rank order: the lead, which has the accent, then by
 * pass rate, most trials first among equals. Charts name and fill the first few. Ranks and styles come from every trial of the
 * eval, so a filter recolours a config in one case only: when it hides the lead, the best
 * config left takes the accent.
 */
export function seriesStyles(
  evalTrials: readonly TrialListItem[],
  shownConfigs: ReadonlySet<string>
): ChartSeries[] {
  const configs = [...groupBy(evalTrials, (trial) => trial.config_slug)]
    .map(([config, trials]) => ({ config, trials }))
    .sort(byConfig)
    .sort((a, b) => b.trials.length - a.trials.length)
  const shown = configs.filter(({ config }) => shownConfigs.has(config))
  const evalLead = leadOf(configs)
  const shownLead = leadOf(shown)
  // The sorts are stable, so `configs`' order breaks a tie: most trials, then name, which is
  // the Overview table's order for equal pass rates.
  const ranked = configs
    .map(({ config, trials }) => ({
      config,
      rate: suitePassRate(trials) ?? -1,
    }))
    .sort(
      (a, b) =>
        Number(b.config === evalLead) - Number(a.config === evalLead) ||
        b.rate - a.rate
    )
    .map(({ config }) => config)
  return ranked
    .filter((config) => shownConfigs.has(config))
    .sort((a, b) => Number(b === shownLead) - Number(a === shownLead))
    .map((config) => {
      const rank = ranked.indexOf(config)
      const shape = SHAPES[rank % SHAPES.length]
      if (config === shownLead) return { config, color: "accent", shape }
      // Rank 0 is the eval's lead, which has the accent wherever it is shown.
      return {
        config,
        ...OTHER_STYLES[(rank - 1) % OTHER_STYLES.length],
        shape,
      }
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
