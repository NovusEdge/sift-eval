import type { TrialListItem } from "@/lib/api"
import { groupBy } from "@/lib/data/groupBy"
import { isGraded } from "@/lib/data/passRate"

import type { ChartSeries } from "./PassRateLine"

/** Fewer spokes than this make a line or a point, which compares nothing. */
export const MIN_SPOKES = 3

/** More polygons than this cannot be told apart, the same count the lines are named to. */
const MOST_DRAWN = 5

export type Tally = { passed: number; graded: number }

export type RadarSpoke = {
  task: string
  /** In the order of the configs asked for. */
  tallies: Tally[]
}

/** Each config's graded trials counted by task. */
function talliesByTask(
  trials: readonly TrialListItem[]
): Map<string, Map<string, Tally>> {
  const own = groupBy(trials.filter(isGraded), (trial) => trial.config_slug)
  return new Map(
    [...own].map(([config, graded]) => [
      config,
      new Map(
        [...groupBy(graded, (trial) => trial.task)].map(([task, repeats]) => [
          task,
          {
            passed: repeats.filter(({ verdict }) => verdict === "pass").length,
            graded: repeats.length,
          },
        ])
      ),
    ])
  )
}

/**
 * A spoke for each task that every config has a graded trial on, by name, and how many of
 * the trials' other tasks that leaves out.
 */
export function radarSpokes(
  trials: readonly TrialListItem[],
  configs: readonly string[]
): { spokes: RadarSpoke[]; leftOut: number } {
  const tallies = talliesByTask(trials)
  const tasks = [...new Set(trials.map((trial) => trial.task))].sort()
  const spokes = tasks.flatMap((task) => {
    const own = configs.flatMap(
      (config) => tallies.get(config)?.get(task) ?? []
    )
    const isShared = own.length > 0 && own.length === configs.length
    return isShared ? [{ task, tallies: own }] : []
  })
  return { spokes, leftOut: tasks.length - spokes.length }
}

/**
 * What a radar draws of the styled configs: those `picked`, or without a pick the ones
 * `radarConfigs` chooses. `drawable` are all that have a polygon to give.
 */
export function radarChoice(
  trials: readonly TrialListItem[],
  series: readonly ChartSeries[],
  picked: readonly string[] | null
): { drawable: ChartSeries[]; drawn: string[]; skipped: string[] } {
  const graded = new Set(trials.filter(isGraded).map((t) => t.config_slug))
  const drawable = series.filter(({ config }) => graded.has(config))
  const ranked = drawable.map(({ config }) => config)
  if (picked) {
    const drawn = ranked.filter((config) => picked.includes(config))
    return { drawable, drawn, skipped: [] }
  }
  return { drawable, ...radarConfigs(trials, ranked, MOST_DRAWN) }
}

/**
 * The configs a radar draws when nobody has picked them: the first `most` of the ranking that
 * still have `MIN_SPOKES` tasks in common. Without that test two configs that ran different
 * tasks would leave the whole chart empty. `skipped` are those passed over on the way.
 */
export function radarConfigs(
  trials: readonly TrialListItem[],
  ranked: readonly string[],
  most: number
): { drawn: string[]; skipped: string[] } {
  const tallies = talliesByTask(trials)
  const drawn: string[] = []
  const skipped: string[] = []
  let shared: string[] | null = null
  for (const config of ranked) {
    if (drawn.length === most) break
    const tasks = tallies.get(config)
    // Nothing graded, so there is no polygon to draw and nothing to say about it.
    if (!tasks) continue
    const inCommon: string[] = shared
      ? shared.filter((task) => tasks.has(task))
      : [...tasks.keys()]
    if (inCommon.length < MIN_SPOKES) {
      skipped.push(config)
      continue
    }
    shared = inCommon
    drawn.push(config)
  }
  return { drawn, skipped }
}
