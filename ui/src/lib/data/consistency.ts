import type { TrialListItem } from "../api"
import { groupBy } from "./groupBy"
import { isGraded } from "./passRate"

/**
 * How many of a config's tasks fall under each heading, over graded trials only.
 *
 * An undecided repeat is neither a pass nor a fail, so a task whose repeats are all
 * undecided counts in `tasks` and under no heading.
 */
export type Consistency = {
  config: string
  /** Tasks with at least one graded trial. */
  tasks: number
  passEvery: number
  /** Includes the tasks in `passEvery`. */
  passAtLeastOnce: number
  alwaysFail: number
  /** Failed at least once, but not every time. */
  sometimesFail: number
}

/** One entry for each config with a graded trial, by name. */
export function consistencyByConfig(
  trials: readonly TrialListItem[]
): Consistency[] {
  return [...groupBy(trials.filter(isGraded), (trial) => trial.config_slug)]
    .map(([config, own]) => configConsistency(config, own))
    .sort((a, b) => (a.config < b.config ? -1 : 1))
}

/** The tasks behind those entries: the ones with a graded trial under any config. */
export function gradedTaskCount(trials: readonly TrialListItem[]): number {
  return new Set(trials.filter(isGraded).map((trial) => trial.task)).size
}

function configConsistency(
  config: string,
  trials: TrialListItem[]
): Consistency {
  const tasks = [...groupBy(trials, (trial) => trial.task).values()]
  const passed = (trial: TrialListItem) => trial.verdict === "pass"
  const failed = (trial: TrialListItem) => trial.verdict === "fail"
  const alwaysFail = tasks.filter((repeats) => repeats.every(failed)).length
  return {
    config,
    tasks: tasks.length,
    passEvery: tasks.filter((repeats) => repeats.every(passed)).length,
    passAtLeastOnce: tasks.filter((repeats) => repeats.some(passed)).length,
    alwaysFail,
    sometimesFail:
      tasks.filter((repeats) => repeats.some(failed)).length - alwaysFail,
  }
}
