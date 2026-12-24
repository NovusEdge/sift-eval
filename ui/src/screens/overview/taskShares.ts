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

/**
 * The radars' figures. Every radar has a spoke for each task with a graded trial, by name.
 * `spokesOf` gives one config's, a task it did not run with nothing graded. In
 * `everySpokes`, `passed` is how many of the configs that ran a task passed every repeat,
 * out of `graded` that ran it.
 */
export function passShares(trials: readonly TrialListItem[]) {
  const graded = trials.filter(isGraded)
  const tallies = talliesByConfig(graded)
  const tasks = [...new Set(graded.map((trial) => trial.task))].sort()
  const byConfig = new Map<string, TaskShares>(
    [...tallies].map(([config, own]) => [
      config,
      new Map([...own].map(([task, tally]) => [task, shareOf(tally)])),
    ])
  )
  const everySpokes: RadarSpoke[] = tasks.map((task) => {
    const ran = [...tallies.values()].flatMap((own) => own.get(task) ?? [])
    const passing = ran.filter((tally) => shareOf(tally) === 1).length
    return { task, tallies: [{ passed: passing, graded: ran.length }] }
  })
  const spokesOf = (config: string): RadarSpoke[] =>
    tasks.map((task) => ({
      task,
      tallies: [tallies.get(config)?.get(task) ?? { passed: 0, graded: 0 }],
    }))
  return { tasks, byConfig, everySpokes, spokesOf }
}
