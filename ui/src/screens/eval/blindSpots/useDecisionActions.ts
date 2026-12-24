import { useState } from "react"

import {
  ApiError,
  type Decision,
  type DecisionList,
  removeDecision,
  saveDecision,
  type UndecidedReport,
} from "@/lib/api"
import {
  decisionOnLine,
  withDecision,
  withoutDecision,
} from "@/lib/data/undecided"
import type { useApi } from "@/lib/useApi"

export type DecisionChoice = { check: string } | { ignored: true }

type Refetch<T> = ReturnType<typeof useApi<T>>["refetch"]

/**
 * Saving and undoing decisions, and what the server said when it would not. A behaviour's
 * message goes once it turns settled or open, and every message goes with the filters.
 */
export function useDecisionActions(
  undecided: { refetch: Refetch<UndecidedReport> },
  decisions: { data: DecisionList | null; refetch: Refetch<DecisionList> },
  filtersKey: string
) {
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set())
  const [failures, setFailures] = useState<ReadonlyMap<string, string>>(
    new Map()
  )
  const [readOnlyMessage, setReadOnlyMessage] = useState<string | null>(null)

  const [seen, setSeen] = useState({ filtersKey, list: decisions.data })
  if (seen.filtersKey !== filtersKey) {
    setSeen({ filtersKey, list: decisions.data })
    setFailures(new Map())
  } else if (seen.list !== decisions.data) {
    setSeen({ filtersKey, list: decisions.data })
    setFailures((held) => withoutResettled(held, seen.list, decisions.data))
  }

  function explain(behaviour: string, error: Error) {
    const code = error instanceof ApiError ? error.code : null
    if (code === "remote_writes_off") {
      setReadOnlyMessage(error.message)
      return
    }
    // The write may have reached the server all the same, so what is held can be old.
    decisions.refetch()
    undecided.refetch()
    // The decision is already gone, so there is nothing to say.
    if (code === "decision_not_found") return
    setFailures((held) => new Map(held).set(behaviour, error.message))
  }

  /**
   * Never rejects: a refusal ends up in `failures` or `readOnlyMessage`, and the answer is
   * false. `behaviour` is a pattern when the decision is one.
   */
  function run(behaviour: string, write: () => Promise<void>) {
    setPending((held) => new Set(held).add(behaviour))
    setFailures((held) => without(held, behaviour))
    return write()
      .then(
        () => true,
        (error: Error) => {
          explain(behaviour, error)
          return false
        }
      )
      .finally(() =>
        setPending((held) => {
          const left = new Set(held)
          left.delete(behaviour)
          return left
        })
      )
  }

  // The decisions are patched at once, so a line dims or undims before the lists answer.
  const settle = (
    behaviour: string,
    choice: DecisionChoice,
    match?: "pattern"
  ) =>
    run(behaviour, async () => {
      const saved = await saveDecision({ behaviour, match, ...choice })
      decisions.refetch((list) => withDecision(list, saved))
      undecided.refetch()
    })

  const undo = (decision: Decision) =>
    run(decision.behaviour, async () => {
      await removeDecision(decision)
      decisions.refetch((list) => withoutDecision(list, decision))
      undecided.refetch()
    })

  return { settle, undo, pending, failures, readOnlyMessage }
}

function withoutResettled(
  held: ReadonlyMap<string, string>,
  before: DecisionList | null,
  after: DecisionList | null
): ReadonlyMap<string, string> {
  if (!before || !after) return held
  const isSettled = (list: DecisionList, behaviour: string) =>
    decisionOnLine({ behaviour }, list.decisions) !== null
  return new Map(
    [...held].filter(
      ([behaviour]) =>
        isSettled(before, behaviour) === isSettled(after, behaviour)
    )
  )
}

function without(
  held: ReadonlyMap<string, string>,
  behaviour: string
): ReadonlyMap<string, string> {
  const left = new Map(held)
  left.delete(behaviour)
  return left
}
