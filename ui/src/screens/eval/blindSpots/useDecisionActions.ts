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
  /** Saved by a batch still under way, so not in the list held yet. */
  const [unlisted, setUnlisted] = useState<Decision[]>([])

  const [seen, setSeen] = useState({ filtersKey, list: decisions.data })
  if (seen.filtersKey !== filtersKey) {
    setSeen({ filtersKey, list: decisions.data })
    setFailures(new Map())
  } else if (seen.list !== decisions.data) {
    setSeen({ filtersKey, list: decisions.data })
    setFailures((held) => withoutResettled(held, seen.list, decisions.data))
  }

  function refetchBoth() {
    decisions.refetch()
    undecided.refetch()
  }

  /** True when the write may have reached the server, so that what is held can be old. */
  function explain(behaviour: string, error: Error): boolean {
    const code = error instanceof ApiError ? error.code : null
    if (code === "remote_writes_off") {
      setReadOnlyMessage(error.message)
      return false
    }
    // The decision is already gone, so there is nothing to say.
    if (code !== "decision_not_found") {
      setFailures((held) => new Map(held).set(behaviour, error.message))
    }
    return true
  }

  function start(behaviours: string[]) {
    setPending((held) => new Set([...held, ...behaviours]))
    setFailures((held) => without(held, behaviours))
  }

  function finish(behaviours: string[]) {
    setPending((held) => {
      const left = new Set(held)
      behaviours.forEach((behaviour) => left.delete(behaviour))
      return left
    })
  }

  /**
   * Never rejects: a refusal ends up in `failures` or `readOnlyMessage`, and the answer is
   * false. `behaviour` is a pattern when the decision is one.
   */
  function run(behaviour: string, write: () => Promise<void>) {
    start([behaviour])
    return write()
      .then(
        () => true,
        (error: Error) => {
          if (explain(behaviour, error)) refetchBoth()
          return false
        }
      )
      .finally(() => finish([behaviour]))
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

  /**
   * One exact decision for each behaviour. Each shows as it is saved, and the lists, which
   * the server reads every trial for, are asked for once at the end.
   */
  async function settleEach(behaviours: string[], choice: DecisionChoice) {
    start(behaviours)
    const saved: Decision[] = []
    await Promise.all(
      behaviours.map(async (behaviour) => {
        try {
          const decision = await saveDecision({ behaviour, ...choice })
          saved.push(decision)
          setUnlisted((held) => [...held, decision])
        } catch (error) {
          explain(behaviour, error as Error)
        }
      })
    )
    decisions.refetch((list) => saved.reduce(withDecision, list))
    undecided.refetch()
    setUnlisted((held) => held.filter((each) => !saved.includes(each)))
    // Only now, so that no line can be undone while it is not in the list held.
    finish(behaviours)
  }

  return {
    settle,
    settleEach,
    undo,
    unlisted,
    pending,
    failures,
    readOnlyMessage,
  }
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
  behaviours: string[]
): ReadonlyMap<string, string> {
  const left = new Map(held)
  behaviours.forEach((behaviour) => left.delete(behaviour))
  return left
}
