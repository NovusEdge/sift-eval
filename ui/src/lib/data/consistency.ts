import type { TrialListItem } from "../api"
import { groupBy } from "./groupBy"
import { isGraded } from "./passRate"

/**
 * Which of a config's tasks fall under each heading, over graded trials only, by name.
 *
 * An undecided repeat is neither a pass nor a fail, so a task whose repeats are all
 * undecided is under `neverPassed` and `neverFailed`.
 */
export type Consistency = {
  config: string
  /** Tasks with at least one graded trial. */
  tasks: number
  passEvery: string[]
  /** Passed at least once, but not every time. */
  passSometimes: string[]
  neverPassed: string[]
  alwaysFail: string[]
  /** Failed at least once, but not every time. */
  sometimesFail: string[]
  neverFailed: string[]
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
  const byTask = groupBy(trials, (trial) => trial.task)
  const result: Consistency = {
    config,
    tasks: byTask.size,
    passEvery: [],
    passSometimes: [],
    neverPassed: [],
    alwaysFail: [],
    sometimesFail: [],
    neverFailed: [],
  }
  for (const task of [...byTask.keys()].sort()) {
    const verdicts = byTask.get(task)!.map((trial) => trial.verdict)
    const passes = verdicts.filter((verdict) => verdict === "pass").length
    const fails = verdicts.filter((verdict) => verdict === "fail").length
    if (passes === verdicts.length) result.passEvery.push(task)
    else if (passes > 0) result.passSometimes.push(task)
    else result.neverPassed.push(task)
    if (fails === verdicts.length) result.alwaysFail.push(task)
    else if (fails > 0) result.sometimesFail.push(task)
    else result.neverFailed.push(task)
  }
  return result
}
