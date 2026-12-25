import {
  gradingErrors,
  shortBatchId,
  shorten,
  withoutGrade,
} from "@/components/sift/format"
import type { BatchProgress, TrialListItem, TrialVerdict } from "@/lib/api"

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

/** A longer name would push the counts off the line. */
const MOST_NAME_CHARACTERS = 40

/** Who ran the trials, which is read from them and not from the filter. */
function subject(trials: readonly TrialListItem[]): {
  text: string
  /** The name in full, where `text` holds it cut. */
  cutName?: string
  /** Set when every trial is of one batch. */
  onlyBatch?: { id: string; label: string }
} {
  const batches = new Set(trials.flatMap((trial) => trial.batch_id ?? []))
  const hasUntracked = trials.some((trial) => trial.batch_id === null)
  if (batches.size === 0) return { text: "Untracked runs covered" }
  const [first] = batches
  const name = trials.find((trial) => trial.batch_id === first)?.batch_name
  const shownName = name && shorten(name, MOST_NAME_CHARACTERS)
  const named =
    batches.size === 1
      ? `Batch ${shownName ?? shortBatchId(first)}`
      : `${batches.size} batches`
  const isOneBatch = batches.size === 1 && !hasUntracked
  return {
    text: hasUntracked ? `${named} and untracked runs covered` : `${named} ran`,
    cutName: batches.size === 1 && shownName !== name ? name! : undefined,
    onlyBatch: isOneBatch ? { id: first, label: named } : undefined,
  }
}

/**
 * The line under Overview's filters: what is shown, then how its trials ended. Passed and
 * failed are always said; the rest only when there are some. A running batch shown alone is
 * said with how far it has got in place of a count of the trials shown.
 */
export function overviewSentence(
  trials: readonly TrialListItem[],
  batches: readonly BatchProgress[] = []
): {
  lead: string
  cutName?: string
  outcomes: OutcomeCount[]
} {
  const configs = new Set(trials.map((trial) => trial.config_slug)).size
  const tasks = new Set(trials.map((trial) => trial.task)).size
  const ran = `${counted(configs, "config")} on ${counted(tasks, "task")}`
  const { text, cutName, onlyBatch } = subject(trials)
  const run = batches.find(
    ({ batch_id, state }) => batch_id === onlyBatch?.id && state === "running"
  )
  return {
    lead: run
      ? `${onlyBatch!.label} is running: ${run.finished} of ${run.planned} trials so far, ${ran}`
      : `${text} ${ran}: ${counted(trials.length, "trial")}`,
    cutName,
    outcomes: COUNTED.flatMap(([verdict, words]) => {
      const count = trials.filter((trial) => trial.verdict === verdict).length
      const isAlwaysSaid = verdict === "pass" || verdict === "fail"
      return count > 0 || isAlwaysSaid ? { verdict, text: words(count) } : []
    }),
  }
}
