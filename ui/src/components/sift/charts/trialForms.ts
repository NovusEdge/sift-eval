import type { TrialListItem } from "@/lib/api"
import { groupByBatch, UNTRACKED } from "@/lib/data/batches"
import { runOrder } from "@/lib/data/grid"
import { isGraded, suitePassRate } from "@/lib/data/passRate"
import type { SeriesPoint } from "@/lib/data/series"

/** At or above this in every batch, lines lie on each other along the top of the chart. */
const NEAR_FULL = 0.9

/**
 * Whether the pass rate dialog opens on the trial strips in place of the lines: every one of
 * `configs` is near 100% in every batch it has a rate in.
 */
export function opensOnTrials(
  points: readonly SeriesPoint[],
  configs: readonly string[]
): boolean {
  const rates = points.flatMap((point) =>
    configs.flatMap((config) => point.configs[config]?.rate ?? [])
  )
  return rates.length > 0 && rates.every((rate) => rate >= NEAR_FULL)
}

export type BatchOutcome = {
  /** The share not passed, or null when no trial of the config in the batch was graded. */
  failed: number | null
  passed: number
  graded: number
}

export type FailureBatch = {
  batchId: string
  startedAt: string
  /** Only the configs that ran in the batch. */
  ran: Record<string, BatchOutcome>
}

/** The batches of `points`, in their order, without those where none of `configs` ran. */
export function failureBatches(
  points: readonly SeriesPoint[],
  configs: readonly string[],
  trials: readonly TrialListItem[]
): FailureBatch[] {
  const trialsOf = new Map(
    groupByBatch(trials).map((batch) => [batch.id, batch.trials])
  )
  return points.flatMap(({ batchId, startedAt }) => {
    const ran: FailureBatch["ran"] = {}
    for (const config of configs) {
      const own = (trialsOf.get(batchId) ?? []).filter(
        (trial) => trial.config_slug === config
      )
      if (own.length === 0) continue
      const rate = suitePassRate(own)
      ran[config] = {
        // The mean of task rates turned over, so that it matches the line of the other form.
        failed: rate === null ? null : 1 - rate,
        passed: own.filter((trial) => trial.verdict === "pass").length,
        graded: own.filter(isGraded).length,
      }
    }
    return Object.keys(ran).length > 0 ? [{ batchId, startedAt, ran }] : []
  })
}

/** The strip's px. All even, since its canvas has one pixel for two of them. */
export const CELL_WIDTH = 8
const CELL_GAP = 2
const BATCH_GAP = 8
/** Room for the "+N" before a strip that does not fit. */
const COUNT_WIDTH = 48

export type StripMark = { trial: TrialListItem; x: number }

export type Strip = {
  marks: StripMark[]
  width: number
  /** The earlier trials that did not fit. */
  notDrawn: number
}

/**
 * A config's trials oldest first, a batch at a time, with those of no batch last, and as many
 * of the newest as fit in `width` px.
 */
export function trialStrip(
  trials: readonly TrialListItem[],
  width: number
): Strip {
  const batches = groupByBatch(trials).sort(
    (a, b) => Number(a.id === UNTRACKED) - Number(b.id === UNTRACKED)
  )
  const marks: StripMark[] = []
  let end = -CELL_GAP
  for (const [batch, { trials: own }] of batches.entries()) {
    const inOrder = own.toSorted((a, b) => (runOrder(a) < runOrder(b) ? -1 : 1))
    for (const [i, trial] of inOrder.entries()) {
      const x = end + (i === 0 && batch > 0 ? BATCH_GAP : CELL_GAP)
      marks.push({ trial, x })
      end = x + CELL_WIDTH
    }
  }
  if (end <= width) return { marks, width: Math.max(end, 0), notDrawn: 0 }

  const room = width - COUNT_WIDTH
  const first = marks.findIndex(({ x }) => end - x <= room)
  const drawn = first === -1 ? [] : marks.slice(first)
  const start = drawn[0]?.x ?? end
  return {
    marks: drawn.map(({ trial, x }) => ({ trial, x: x - start })),
    width: end - start,
    notDrawn: marks.length - drawn.length,
  }
}
