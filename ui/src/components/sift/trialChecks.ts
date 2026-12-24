import { type CheckResult, type CheckVerdict, fetchTrial } from "@/lib/api"
import type { TrialListItem } from "@/lib/api"

const requests = new Map<string, Promise<CheckResult[]>>()
const answers = new Map<string, CheckResult[]>()

// The verdict is in the key so that a regraded trial is asked for again.
const keyOf = ({ task, config_slug, trial_id, verdict }: TrialListItem) =>
  JSON.stringify([task, config_slug, trial_id, verdict])

/** The checks already held, so that a card opened again shows them at once. */
export const heldChecks = (trial: TrialListItem) => answers.get(keyOf(trial))

/** One request for each trial in a session. A request that failed is made again. */
export function loadChecks(trial: TrialListItem): Promise<CheckResult[]> {
  const key = keyOf(trial)
  let request = requests.get(key)
  if (!request) {
    request = fetchTrial(trial.task, trial.config_slug, trial.trial_id).then(
      ({ grade }) => {
        const checks = grade?.checks ?? []
        answers.set(key, checks)
        return checks
      }
    )
    requests.set(key, request)
    request.catch(() => requests.delete(key))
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
