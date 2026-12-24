import type { TaskShares } from "./taskShares"

/** As many tasks or checks as a cell names before it counts them. */
const MOST_TASKS_NAMED = 2
const MOST_CHECKS_NAMED = 3

type CheckFailures = { name: string; failedTrials: number | null }

/** A task is failed when none of the config's graded trials of it passed. */
function taskLine(shares: TaskShares | undefined): string {
  if (!shares || shares.size === 0) return "no graded trials"
  const failed = [...shares]
    .flatMap(([task, share]) => (share === 0 ? task : []))
    .sort()
  if (failed.length === 0) {
    // "Passes every task" beside 86% would read as a contradiction.
    const passesEveryRepeat = [...shares.values()].every((share) => share === 1)
    return passesEveryRepeat ? "passes every task" : "no task fails every time"
  }
  if (failed.length <= MOST_TASKS_NAMED) return `fails ${failed.join(", ")}`
  return `fails ${failed.length} of ${shares.size} tasks`
}

/** `checks` come most failed trials first. Null without a count from the server for each. */
function checkLine(checks: readonly CheckFailures[]): string | null {
  if (checks.some(({ failedTrials }) => failedTrials === null)) return null
  const names = checks
    .filter(({ failedTrials }) => failedTrials! > 0)
    .map(({ name }) => name)
  if (names.length === 0) return null
  if (names.length === 1) return `on ${names[0]} only`
  if (names.length === 2) return `on ${names[0]} and ${names[1]}`
  const rest = names.length - MOST_CHECKS_NAMED
  const named = names.slice(0, MOST_CHECKS_NAMED).join(", ")
  return rest > 0 ? `on ${named} and ${rest} more` : `on ${named}`
}

/** What one config's cell says about where it fails. */
export function failureLines(
  shares: TaskShares | undefined,
  checks: readonly CheckFailures[]
) {
  const failsNoTaskOutright =
    !!shares && shares.size > 0 && [...shares.values()].every((s) => s > 0)
  const checkNames = checkLine(checks)
  return {
    tasks: taskLine(shares),
    // Under "no task fails every time" a bare "on docs" would have nothing to hang on.
    checks:
      checkNames && failsNoTaskOutright
        ? `some trials fail ${checkNames}`
        : checkNames,
  }
}
