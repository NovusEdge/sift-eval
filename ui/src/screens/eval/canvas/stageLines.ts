import type { TaskDefinition, TrialListItem } from "@/lib/api"
import { isGraded } from "@/lib/data/passRate"

import {
  type ChainCheck,
  tasksByPassRate,
  verdictResults,
} from "../checkResults"

/**
 * Amber for a check that passed every trial: it may be a blind spot. `hasCounts` tells a
 * check that never ran from one whose counts have not loaded.
 */
export function checkLine(
  check: ChainCheck,
  hasCounts: boolean
): { text: string; isAmber: boolean } | null {
  if (!check.results || check.results.ran === 0) {
    return hasCounts ? { text: "never ran", isAmber: false } : null
  }
  const { ran, passed, undecided, failed, errors } = check.results
  if (passed === ran) {
    return { text: `never failed in ${ran}`, isAmber: true }
  }
  // Fails lead; "of N" follows whichever comes first.
  const [first, ...rest] = [
    failed > 0 && `fails ${failed}`,
    errors > 0 && `could not grade ${errors}`,
    undecided > 0 && `undecided ${undecided}`,
  ].filter((part) => part !== false)
  return { text: [`${first} of ${ran}`, ...rest].join(" · "), isAmber: false }
}

export function tasksLine(
  tasks: readonly TaskDefinition[],
  trials: readonly TrialListItem[] | null
): string | null {
  if (!trials) return null
  // Ungraded tasks sort last, so a first one without a grade means none has one.
  const [worst] = tasksByPassRate(tasks, trials)
  if (!worst || worst.rate.graded === 0) return null
  const { passed, graded } = worst.rate
  if (passed === graded) return "all graded tasks pass"
  return `worst: ${worst.task.name}, ${passed} of ${graded} pass`
}

/** Best by pass rate, then by more graded trials, then by the eval's order. */
export function configsLine(
  configs: readonly string[],
  trials: readonly TrialListItem[] | null
): string | null {
  if (!trials) return null
  const graded = trials.filter(isGraded)
  const [best] = configs
    .map((config) => {
      const own = graded.filter((trial) => trial.config_slug === config)
      const passed = own.filter((trial) => trial.verdict === "pass").length
      return { config, passed, graded: own.length }
    })
    .filter((rate) => rate.graded > 0)
    .sort(
      (a, b) => b.passed / b.graded - a.passed / a.graded || b.graded - a.graded
    )
  if (!best) return null
  return `best: ${best.config}, ${best.passed} of ${best.graded} pass`
}

export function verdictLine(
  trials: readonly TrialListItem[] | null
): string | null {
  if (!trials) return null
  const { passed, ran } = verdictResults(trials)
  return ran === 0 ? null : `${passed} of ${ran} pass`
}
