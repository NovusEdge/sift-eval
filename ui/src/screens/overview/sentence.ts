import {
  gradingErrors,
  shortBatchId,
  withoutGrade,
} from "@/components/sift/format"
import type { TrialListItem, TrialVerdict } from "@/lib/api"

export type OutcomeCount = { verdict: TrialVerdict; text: string }

const COUNTED: [TrialVerdict, (count: number) => string][] = [
  ["pass", (count) => `${count} passed`],
  ["fail", (count) => `${count} failed`],
  ["uncertain", (count) => `${count} undecided`],
  ["error", gradingErrors],
  ["ungraded", withoutGrade],
]

const counted = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? "" : "s"}`

/** Who ran the trials, which is read from them and not from the filter. */
function subject(trials: readonly TrialListItem[]): string {
  const batches = new Set(trials.flatMap((trial) => trial.batch_id ?? []))
  const hasUntracked = trials.some((trial) => trial.batch_id === null)
  if (batches.size === 0) return "Untracked runs covered"
  const [first] = batches
  const named =
    batches.size === 1
      ? `Batch ${shortBatchId(first)}`
      : `${batches.size} batches`
  return hasUntracked ? `${named} and untracked runs covered` : `${named} ran`
}

/**
 * The line under Overview's filters: what is shown, then how its trials ended. Passed and
 * failed are always said; the rest only when there are some.
 */
export function overviewSentence(trials: readonly TrialListItem[]): {
  lead: string
  outcomes: OutcomeCount[]
} {
  const configs = new Set(trials.map((trial) => trial.config_slug)).size
  const tasks = new Set(trials.map((trial) => trial.task)).size
  const ran = `${counted(configs, "config")} on ${counted(tasks, "task")}`
  return {
    lead: `${subject(trials)} ${ran}: ${counted(trials.length, "trial")}`,
    outcomes: COUNTED.flatMap(([verdict, words]) => {
      const count = trials.filter((trial) => trial.verdict === verdict).length
      const isAlwaysSaid = verdict === "pass" || verdict === "fail"
      return count > 0 || isAlwaysSaid ? { verdict, text: words(count) } : []
    }),
  }
}
