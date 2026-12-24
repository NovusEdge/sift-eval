import type { TrialListItem } from "@/lib/api"
import {
  type Batch,
  groupByBatch,
  previousBatch,
  UNTRACKED,
} from "@/lib/data/batches"
import { groupBy } from "@/lib/data/groupBy"
import {
  isGraded,
  type PassRateRange,
  passRateRange,
  type ShakyTrials,
  shakyTrialIds,
  suitePassRate,
} from "@/lib/data/passRate"
import { trustMark } from "@/lib/data/trust"

import {
  changeWarning,
  type RowWarning,
  warningOver,
} from "../agents/rowWarning"

export type ExperimentGroup = {
  /** `UNTRACKED` for the batches run without an experiment. */
  name: string
  /** Newest first, with the trials that have no batch last. */
  batches: BatchRow[]
}

export type BatchRow = {
  /** `UNTRACKED` for the trials that have no batch. */
  id: string
  startedAt: string
  /** Every trial, graded or not. */
  trials: number
  /** Null when nothing was graded. */
  passRate: PassRateRange | null
  rateWarning: RowWarning | null
  /** Null unless every config in the batch has a graded batch before this one. */
  previousRate: number | null
  changeWarning: RowWarning | null
  passed: number
  undecided: number
  failed: number
}

/**
 * The experiments, the one that ran last first and the untracked batches after them.
 * `baseline` is where previous batches come from, so it holds batches that a filter keeps
 * out of `trials`.
 */
export function experimentGroups(
  trials: readonly TrialListItem[],
  baseline: readonly TrialListItem[],
  summary: ShakyTrials,
  /** A share: 5 points is 0.05. */
  threshold: number
): ExperimentGroup[] {
  const baselineBatches = groupByBatch(baseline)
  const newestFirst = groupByBatch(trials).reverse()
  const rows = untrackedLast(newestFirst, ({ id }) => id).flatMap((batch) =>
    [...groupBy(batch.trials, experimentOf)].map(([experiment, own]) => ({
      experiment,
      row: batchRow(
        { ...batch, trials: own },
        baselineBatches,
        summary,
        threshold
      ),
    }))
  )
  const groups = [...groupBy(rows, ({ experiment }) => experiment)].map(
    ([name, own]) => ({ name, batches: own.map(({ row }) => row) })
  )
  return untrackedLast(groups, ({ name }) => name)
}

const experimentOf = (trial: TrialListItem) => trial.experiment ?? UNTRACKED

function untrackedLast<T>(items: T[], nameOf: (item: T) => string): T[] {
  const isUntracked = (item: T) => nameOf(item) === UNTRACKED
  return [
    ...items.filter((item) => !isUntracked(item)),
    ...items.filter(isUntracked),
  ]
}

function batchRow(
  { id, startedAt, trials }: Batch,
  baselineBatches: readonly Batch[],
  summary: ShakyTrials,
  threshold: number
): BatchRow {
  const passRate = passRateRange(trials, shakyTrialIds(summary))
  const previous = previousResult(id, trials, baselineBatches)
  const mark =
    passRate &&
    trustMark({
      range: passRate,
      trials,
      threshold,
      comparedWith: previous?.rate ?? null,
    })
  // "change" says that the warning belongs beside the arrow instead.
  const isRateShaky = mark === "rate" || mark === "few-trials"
  const count = (verdict: TrialListItem["verdict"]) =>
    trials.filter((trial) => trial.verdict === verdict).length
  return {
    id,
    startedAt,
    trials: trials.length,
    passRate,
    rateWarning: isRateShaky ? warningOver(trials, summary) : null,
    previousRate: previous?.rate ?? null,
    changeWarning: previous && changeWarning(trials, previous, summary),
    passed: count("pass"),
    undecided: count("uncertain"),
    failed: count("fail"),
  }
}

/**
 * The same configs in their previous batches. A config without one leaves nothing to compare
 * the whole batch with, so the answer is null and not a rate over the other configs.
 */
function previousResult(
  batchId: string,
  trials: readonly TrialListItem[],
  baselineBatches: readonly Batch[]
): { rate: number; trials: TrialListItem[] } | null {
  const configs = new Set(
    trials.filter(isGraded).map((trial) => trial.config_slug)
  )
  const previousTrials: TrialListItem[] = []
  for (const config of configs) {
    const own = previousBatch(baselineBatches, batchId, config)?.trials.filter(
      (trial) => trial.config_slug === config
    )
    if (!own?.some(isGraded)) return null
    previousTrials.push(...own)
  }
  const rate = suitePassRate(previousTrials)
  return rate === null ? null : { rate, trials: previousTrials }
}
