import type { RadarSpoke, Tally } from "@/components/sift/charts/radarData"
import type { TrialListItem } from "@/lib/api"
import { groupBy } from "@/lib/data/groupBy"
import { isGraded } from "@/lib/data/passRate"

/** A config's share of passed trials for each task it has a graded one on. */
export type TaskShares = Map<string, number>

const shareOf = ({ passed, graded }: Tally) => passed / graded

/** Each config's graded trials counted by task. */
function talliesByConfig(graded: readonly TrialListItem[]) {
  return new Map(
    [...groupBy(graded, (trial) => trial.config_slug)].map(([config, own]) => [
      config,
      new Map(
        [...groupBy(own, (trial) => trial.task)].map(([task, repeats]) => [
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

/** The three rings of a task chart, as shares of its radius. */
export const RINGS = { never: 0.35, sometimes: 0.68, always: 1 }

/**
 * How far out a task's dot sits. One config's share names a ring. A share of configs, with
 * `isContinuous`, lies in proportion between the never and always rings.
 */
export function ringRadius(share: number, isContinuous: boolean) {
  if (isContinuous) {
    return RINGS.never + share * (RINGS.always - RINGS.never)
  }
  if (share === 0) return RINGS.never
  return share === 1 ? RINGS.always : RINGS.sometimes
}

/** The angle of spoke `index` of `count`, clockwise from the top, in SVG's coordinates. */
export const spokeAngle = (index: number, count: number) =>
  (index / count) * 2 * Math.PI - Math.PI / 2

/** The spoke nearest to a point `dx`, `dy` from the centre. */
export function nearestSpoke(dx: number, dy: number, count: number) {
  const turns = (Math.atan2(dy, dx) + Math.PI / 2) / (2 * Math.PI)
  return (Math.round(turns * count) + count) % count
}

/**
 * The charts' figures. Every chart has a spoke for each task with a graded trial, in one
 * order: easiest first by the share of configs that pass it, ties by name.
 * `spokesOf` gives one config's, a task it did not run with nothing graded. In
 * `everySpokes`, `passed` is how many of the configs that ran a task passed every repeat,
 * out of `graded` that ran it.
 */
export function passShares(trials: readonly TrialListItem[]) {
  const graded = trials.filter(isGraded)
  const tallies = talliesByConfig(graded)
  const byConfig = new Map<string, TaskShares>(
    [...tallies].map(([config, own]) => [
      config,
      new Map([...own].map(([task, tally]) => [task, shareOf(tally)])),
    ])
  )
  const everySpokes: RadarSpoke[] = [...new Set(graded.map(({ task }) => task))]
    .map((task) => {
      const ran = [...tallies.values()].flatMap((own) => own.get(task) ?? [])
      const passing = ran.filter((tally) => shareOf(tally) === 1).length
      return { task, tallies: [{ passed: passing, graded: ran.length }] }
    })
    .sort(
      (a, b) =>
        shareOf(b.tallies[0]) - shareOf(a.tallies[0]) ||
        a.task.localeCompare(b.task)
    )
  const tasks = everySpokes.map(({ task }) => task)
  const spokesOf = (config: string): RadarSpoke[] =>
    tasks.map((task) => ({
      task,
      tallies: [tallies.get(config)?.get(task) ?? { passed: 0, graded: 0 }],
    }))
  return { tasks, byConfig, everySpokes, spokesOf }
}
