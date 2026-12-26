import type { TaskDefinition, TrialListItem } from "@/lib/api"
import { isGraded } from "@/lib/data/passRate"

import {
  type ChainCheck,
  tasksByPassRate,
  verdictResults,
} from "../checkResults"

/** Amber for a check that never failed: it may be a blind spot. */
export function checkLine(
  check: ChainCheck
): { text: string; isAmber: boolean } | null {
  if (!check.results || check.results.ran === 0) return null
  const { ran, failed } = check.results
  return failed > 0
    ? { text: `fails ${failed} of ${ran}`, isAmber: false }
    : { text: `never failed in ${ran}`, isAmber: true }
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
  return `worst: ${worst.task.name}, ${passed} of ${graded} pass`
}

export function configsLine(
  configs: readonly string[],
  trials: readonly TrialListItem[] | null
): string | null {
  if (!trials) return null
  const graded = trials.filter(isGraded)
  let best: { config: string; passed: number; graded: number } | null = null
  for (const config of configs) {
    const own = graded.filter((trial) => trial.config_slug === config)
    const passed = own.filter((trial) => trial.verdict === "pass").length
    if (own.length > 0 && (!best || passed > best.passed)) {
      best = { config, passed, graded: own.length }
    }
  }
  return best && `best: ${best.config}, ${best.passed} of ${best.graded} pass`
}

export function verdictLine(
  trials: readonly TrialListItem[] | null
): string | null {
  if (!trials) return null
  const { passed, ran } = verdictResults(trials)
  return ran === 0 ? null : `${passed} of ${ran} pass`
}
