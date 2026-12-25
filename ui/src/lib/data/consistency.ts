import type { TrialListItem } from "../api"
import { runOrder } from "./grid"
import { groupBy } from "./groupBy"
import { isGraded } from "./passRate"

/** How the graded repeats of a task agree, worst first. */
export const REPEAT_STATES = ["fail", "mixed", "pass"] as const

export type RepeatState = (typeof REPEAT_STATES)[number]

export type TaskRepeats = {
  task: string
  /** Out of the graded runs. An undecided run is graded and is no pass. */
  passed: number
  graded: number
  /** The first run that did not pass, or the first run when all did. */
  opens: string
}

/**
 * A config's tasks under the trials given, each in one list, by name. A task it has no trial
 * of is in none.
 */
export type Consistency = Record<RepeatState, TaskRepeats[]> & {
  config: string
  /** One graded run, passed or failed: there is no second one to agree or disagree with it. */
  oneRun: TaskRepeats[]
  /** No run that says anything: none graded, or every graded one undecided. */
  noVerdict: TaskRepeats[]
}

/**
 * Each task with a verdict under the state its runs ended in, a task with one run by that
 * run's result. Consistency compares repeats and leaves those out; a view of outcomes
 * cannot, or a config that ran each task once would show nothing.
 */
export function outcomesByState(
  entry: Consistency
): Record<RepeatState, TaskRepeats[]> {
  const withOnce = (state: "fail" | "pass") =>
    [
      ...entry[state],
      ...entry.oneRun.filter(({ passed }) => passed > 0 === (state === "pass")),
    ].sort((a, b) => a.task.localeCompare(b.task))
  return { fail: withOnce("fail"), mixed: entry.mixed, pass: withOnce("pass") }
}

/** The tasks of an entry that are in one of the three states. */
export const comparedCount = (entry: Consistency): number =>
  entry.fail.length + entry.mixed.length + entry.pass.length

/**
 * One entry for each config with a trial. Worst first: by the share of compared tasks that
 * fail every time, then by the share that is mixed. Entries with none compared come last.
 */
export function consistencyByConfig(
  trials: readonly TrialListItem[]
): Consistency[] {
  return [...groupBy(trials, (trial) => trial.config_slug)]
    .map(([config, own]) => configConsistency(config, own))
    .sort(worstFirst)
}

/** The tasks with a graded trial under any config. */
export function gradedTaskCount(trials: readonly TrialListItem[]): number {
  return new Set(trials.filter(isGraded).map((trial) => trial.task)).size
}

function configConsistency(
  config: string,
  trials: TrialListItem[]
): Consistency {
  const result: Consistency = {
    config,
    fail: [],
    mixed: [],
    pass: [],
    oneRun: [],
    noVerdict: [],
  }
  const byTask = groupBy(trials, (trial) => trial.task)
  for (const task of [...byTask.keys()].sort()) {
    const runs = byTask
      .get(task)!
      .toSorted((a, b) => (runOrder(a) < runOrder(b) ? -1 : 1))
    const verdicts = runs.filter(isGraded).map((trial) => trial.verdict)
    const passed = verdicts.filter((verdict) => verdict === "pass").length
    const opens = runs.find((trial) => trial.verdict !== "pass") ?? runs[0]
    result[listOf(verdicts, passed)].push({
      task,
      passed,
      graded: verdicts.length,
      opens: opens.trial_id,
    })
  }
  return result
}

function listOf(
  verdicts: TrialListItem["verdict"][],
  passed: number
): RepeatState | "oneRun" | "noVerdict" {
  // Also true of no verdicts at all.
  if (verdicts.every((verdict) => verdict === "uncertain")) return "noVerdict"
  if (verdicts.length === 1) return "oneRun"
  if (passed === verdicts.length) return "pass"
  return verdicts.every((verdict) => verdict === "fail") ? "fail" : "mixed"
}

function worstFirst(a: Consistency, b: Consistency): number {
  const share = (entry: Consistency, state: RepeatState) =>
    entry[state].length / (comparedCount(entry) || 1)
  return (
    Number(comparedCount(a) === 0) - Number(comparedCount(b) === 0) ||
    share(b, "fail") - share(a, "fail") ||
    share(b, "mixed") - share(a, "mixed") ||
    a.config.localeCompare(b.config)
  )
}
