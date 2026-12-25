import { fetchDecisionCoverage, type ListedDecision } from "@/lib/api"
import { refusalMessage } from "@/lib/data/behaviourPattern"
import { coveredLines } from "@/lib/data/undecided"
import { useApi } from "@/lib/useApi"

/**
 * What the server says a pattern covers; nothing is asked for an empty or refused one.
 * `decisions` makes it ask again after a save or an undo.
 */
export function useCoverage(pattern: string, decisions: ListedDecision[]) {
  const answer = useApi(
    async () =>
      pattern && !refusalMessage(pattern)
        ? fetchDecisionCoverage(pattern)
        : null,
    [pattern, decisions],
    { refetchOnFocus: true }
  )
  return {
    covered: answer.data ? coveredLines(answer.data.covered) : null,
    problem: answer.error?.message ?? null,
  }
}
