import { batchOption, formatAgo } from "@/components/sift/format"
import type { BatchProgress } from "@/lib/api"
import { hasValue, type SeriesPoint } from "@/lib/data/series"
import { formatDuration } from "@/screens/failures/trialText"

/** How long a run that was not heard from keeps its bar. */
const STOPPED_SHOWN_FOR_MS = 24 * 60 * 60_000
const MOST_RUNNING_BARS = 3
const MOST_STOPPED_BARS = 3

export type RunBars = {
  /** Newest first, as the server lists batches. */
  shown: BatchProgress[]
  /** Running batches past the last bar. */
  moreRunning: number
}

/**
 * Which batches get a bar: every running one up to a limit, a stopped one until it is a day old
 * or dismissed, and a finished one only while `justFinished` names it.
 */
export function runBars(
  batches: readonly BatchProgress[],
  {
    now,
    dismissed,
    justFinished,
  }: {
    now: number
    dismissed: ReadonlySet<string>
    justFinished: ReadonlySet<string>
  }
): RunBars {
  let running = 0
  let stopped = 0
  const shown = batches.filter((batch) => {
    if (batch.state === "running") return ++running <= MOST_RUNNING_BARS
    if (batch.state === "finished") return justFinished.has(batch.batch_id)
    const isRecent = now - Date.parse(batch.heartbeat_at) < STOPPED_SHOWN_FOR_MS
    if (!isRecent || dismissed.has(batch.batch_id)) return false
    return ++stopped <= MOST_STOPPED_BARS
  })
  return { shown, moreRunning: Math.max(0, running - MOST_RUNNING_BARS) }
}

const STATES_IN_ORDER = ["running", "stopped", "finished"] as const

/**
 * The bars as a folded list shows them: one lead, and the others behind a count. The lead is
 * the newest running batch, or the newest batch where none runs.
 */
export function foldRunBars({ shown, moreRunning }: RunBars): {
  lead: BatchProgress | undefined
  others: BatchProgress[]
  /** The others and the running batches that have no bar. */
  othersCount: number
  /** "2 running, 1 stopped" */
  othersText: string
} {
  const lead = shown.find(({ state }) => state === "running") ?? shown[0]
  const others = shown.filter((batch) => batch !== lead)
  const counts = { running: moreRunning, stopped: 0, finished: 0 }
  for (const { state } of others) counts[state] += 1
  return {
    lead,
    others,
    othersCount: others.length + moreRunning,
    othersText: STATES_IN_ORDER.filter((state) => counts[state] > 0)
      .map((state) => `${counts[state]} ${state}`)
      .join(", "),
  }
}

/**
 * The batches whose figures are still partial: none is compared with another or picked as
 * the newest. A stopped batch gets no more trials, and one with no progress was run by an
 * older sift, so both count as finished.
 */
export function runningIds(batches: readonly BatchProgress[]): Set<string> {
  return new Set(
    batches
      .filter(({ state }) => state === "running")
      .map(({ batch_id }) => batch_id)
  )
}

/** The newest batch that is not running, or the newest one where all of them are. */
export function newestFinished<T extends { id: string }>(
  oldestFirst: readonly T[],
  running: ReadonlySet<string>
): T | undefined {
  return (
    oldestFirst.findLast(({ id }) => !running.has(id)) ?? oldestFirst.at(-1)
  )
}

/** The trials a change between batches can be worked out from, on either side of it. */
export function finishedTrials<T extends { batch_id: string | null }>(
  trials: readonly T[],
  running: ReadonlySet<string>
): T[] {
  return trials.filter(
    ({ batch_id }) => batch_id === null || !running.has(batch_id)
  )
}

/**
 * The points of a chart over batches. A running batch keeps only the configs that have no
 * finished batch, which would otherwise have nothing to show.
 */
export function finishedPoints(
  points: readonly SeriesPoint[],
  running: ReadonlySet<string>
): SeriesPoint[] {
  const finished = new Set(
    points
      .filter(({ batchId }) => !running.has(batchId))
      .flatMap(({ configs }) => Object.keys(configs))
  )
  return points
    .map((point) => {
      if (!running.has(point.batchId)) return point
      const configs = Object.entries(point.configs).filter(
        ([config]) => !finished.has(config)
      )
      return { ...point, configs: Object.fromEntries(configs) }
    })
    .filter(hasValue)
}

/** The trials of every running batch together, or null when none runs. */
export function runningCount(
  batches: readonly BatchProgress[]
): { finished: number; planned: number } | null {
  const running = batches.filter(({ state }) => state === "running")
  if (running.length === 0) return null
  return running.reduce(
    (total, batch) => ({
      finished: total.finished + batch.finished,
      planned: total.planned + batch.planned,
    }),
    { finished: 0, planned: 0 }
  )
}

export function titlePrefix(batches: readonly BatchProgress[]): string {
  const count = runningCount(batches)
  return count ? `(${count.finished}/${count.planned}) ` : ""
}

/** The parts of a batch's track, in percent. Only a running batch has trials in flight. */
export function trackShares({
  state,
  planned,
  started,
  finished,
}: BatchProgress) {
  const percent = (trials: number) =>
    planned > 0 ? Math.min(100, (trials / planned) * 100) : 0
  return {
    finished: percent(finished),
    inFlight:
      state === "running"
        ? Math.min(percent(started - finished), 100 - percent(finished))
        : 0,
  }
}

/** The batch's name, or what the batch picker calls one without a name. */
export function runName({ batch_id, name, started_at }: BatchProgress): string {
  if (name) return name
  return batchOption({ id: batch_id, startedAt: started_at }).label
}

export function progressLabel(batch: BatchProgress): string {
  return `Batch ${runName(batch)}: ${batch.finished} of ${batch.planned} trials finished`
}

/** A time span from a server time to `end`, at least a second, in whole seconds. */
export function spanSince(startedAt: string, end: number): string {
  const seconds = Math.floor((end - Date.parse(startedAt)) / 1000)
  return formatDuration(Math.max(1, seconds) * 1000)
}

/**
 * "about 4m left", from the time each finished trial has taken so far. Null until enough have
 * finished that every job has had its turn, and once none is left.
 */
export function timeLeft(batch: BatchProgress, now: number): string | null {
  const { finished, planned, jobs, started_at } = batch
  if (finished < Math.max(3, jobs) || finished >= planned) return null
  const elapsed = now - Date.parse(started_at)
  if (elapsed <= 0) return null
  const minutes = Math.round(
    ((elapsed / finished) * (planned - finished)) / 60_000
  )
  if (minutes < 1) return "under 1m left"
  if (minutes < 60) return `about ${minutes}m left`
  return `about ${Math.floor(minutes / 60)}h ${minutes % 60}m left`
}

export const stoppedText = ({ finished, planned }: BatchProgress) =>
  `stopped at ${finished} of ${planned}`

export function lastHeard({ heartbeat_at }: BatchProgress, now: number) {
  const ago = formatAgo(heartbeat_at, now)
  return `last heard ${ago === "now" ? "just now" : ago}`
}

export function finishedText(batch: BatchProgress): string {
  const { finished, planned, started_at, ended_at, heartbeat_at } = batch
  const took = spanSince(started_at, Date.parse(ended_at ?? heartbeat_at))
  return `finished · ${finished} of ${planned} · ${took}`
}

/** The ids held under the dismissal key. Anything else there counts as nothing dismissed. */
export function parseDismissed(text: string | null): Set<string> {
  try {
    const ids: unknown = JSON.parse(text ?? "[]")
    if (!Array.isArray(ids)) return new Set()
    return new Set(ids.filter((id) => typeof id === "string"))
  } catch {
    return new Set()
  }
}

/** The new text for the key. The oldest ids are dropped: their bars are long gone. */
export function addDismissed(text: string | null, batchId: string): string {
  return JSON.stringify([...parseDismissed(text), batchId].slice(-50))
}
