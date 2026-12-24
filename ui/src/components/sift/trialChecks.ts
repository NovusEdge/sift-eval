import { type CheckResult, type CheckVerdict, fetchTrial } from "@/lib/api"
import type { TrialListItem } from "@/lib/api"

// Held by the list's own trial object. A refetch of the list makes new objects, so a
// regrade is asked for again even where it leaves the verdict as it was.
const requests = new WeakMap<TrialListItem, Promise<CheckResult[]>>()
const answers = new WeakMap<TrialListItem, CheckResult[]>()

/** The checks already held, so that a card opened again shows them at once. */
export const heldChecks = (trial: TrialListItem) => answers.get(trial)

/** One request for each trial of a loaded list. A request that failed is made again. */
export function loadChecks(trial: TrialListItem): Promise<CheckResult[]> {
  let request = requests.get(trial)
  if (!request) {
    request = fetchTrial(trial.task, trial.config_slug, trial.trial_id).then(
      ({ grade }) => {
        const checks = grade?.checks ?? []
        answers.set(trial, checks)
        return checks
      }
    )
    requests.set(trial, request)
    request.catch(() => requests.delete(trial))
  }
  return request
}

const CONCERN: Record<CheckVerdict, number> = {
  fail: 0,
  uncertain: 1,
  error: 2,
  pass: 3,
  skipped: 4,
}

/** Failed checks first, then undecided ones; run order within each. */
export const byConcern = (checks: readonly CheckResult[]) =>
  checks.toSorted((a, b) => CONCERN[a.verdict] - CONCERN[b.verdict])
