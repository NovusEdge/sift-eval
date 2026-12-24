import { useEffect, useState } from "react"

import { fetchDecisionCoverage, type ListedDecision } from "@/lib/api"
import { tooWideMessage } from "@/lib/data/behaviourPattern"
import { coveredLines } from "@/lib/data/undecided"
import { useApi } from "@/lib/useApi"

const PAUSE_MS = 300

/**
 * The pattern being typed, and what the server says it covers once typing pauses. `decisions`
 * makes it ask again after a save or an undo.
 */
export function usePattern(decisions: ListedDecision[]) {
  const [text, setText] = useState("")
  const [asked, setAsked] = useState("")
  useEffect(() => {
    const timer = setTimeout(() => setAsked(text), PAUSE_MS)
    return () => clearTimeout(timer)
  }, [text])
  const answer = useApi(
    async () =>
      asked && !tooWideMessage(asked) ? fetchDecisionCoverage(asked) : null,
    [asked, decisions]
  )
  // An answer for an earlier text says nothing about this one.
  const isCurrent = asked === text && text !== ""
  return {
    text,
    setText,
    refusal: tooWideMessage(text),
    covered:
      isCurrent && answer.data ? coveredLines(answer.data.covered) : null,
    problem: isCurrent ? (answer.error?.message ?? null) : null,
  }
}
