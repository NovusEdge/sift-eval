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
  type UndecidedLine,
  withDecision,
  withoutDecision,
} from "@/lib/data/undecided"
import type { useApi } from "@/lib/useApi"

export type DecisionChoice = { check: string } | { ignored: true }

type Refetch<T> = ReturnType<typeof useApi<T>>["refetch"]

/** Saving and undoing decisions, and what the server said when it would not. */
export function useDecisionActions(
  undecided: { refetch: Refetch<UndecidedReport> },
  decisions: { refetch: Refetch<DecisionList> }
) {
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set())
  const [failures, setFailures] = useState<ReadonlyMap<string, string>>(
    new Map()
  )
  const [readOnlyMessage, setReadOnlyMessage] = useState<string | null>(null)

  function explain(behaviour: string, error: Error) {
    const code = error instanceof ApiError ? error.code : null
    if (code === "remote_writes_off") {
      setReadOnlyMessage(error.message)
      return
    }
    // The decision is already gone, so there is nothing to say, only old data to replace.
    if (code === "decision_not_found") {
      decisions.refetch()
      undecided.refetch()
      return
    }
    setFailures((held) => new Map(held).set(behaviour, error.message))
  }

  /** Never rejects: a refusal ends up in `failures` or `readOnlyMessage`. */
  function run(behaviour: string, write: () => Promise<void>) {
    setPending((held) => new Set(held).add(behaviour))
    setFailures((held) => without(held, behaviour))
    return write()
      .catch((error: Error) => explain(behaviour, error))
      .finally(() =>
        setPending((held) => {
          const left = new Set(held)
          left.delete(behaviour)
          return left
        })
      )
  }

  /** The undecided list is not asked for again, so the line stays where it is. */
  const settle = (behaviour: string, choice: DecisionChoice) =>
    run(behaviour, async () => {
      const saved = await saveDecision({ behaviour, ...choice })
      decisions.refetch((list) => withDecision(list, saved))
    })

  /** `line` is the line the decision settles, when the list shows one. */
  const undo = (decision: Decision, line?: UndecidedLine) =>
    run(decision.behaviour, async () => {
      await removeDecision(decision)
      decisions.refetch((list) => withoutDecision(list, decision))
      undecided.refetch(line && ((report) => withLine(report, line)))
    })

  return { settle, undo, pending, failures, readOnlyMessage }
}

/** The report with `line` in it, in every task that does not list it already. */
export function withLine(
  report: UndecidedReport,
  { behaviour, tasks: lineTasks }: UndecidedLine
): UndecidedReport {
  const tasks = { ...report.tasks }
  for (const each of lineTasks) {
    const { task, trials, verdicts, taskTrials, taskVerdicts } = each
    const entry = tasks[task] ?? {
      trials: taskTrials,
      verdicts: taskVerdicts,
      undecided: [],
    }
    if (entry.undecided.some((row) => row.behaviour === behaviour)) continue
    const row = { behaviour, trials, verdicts }
    tasks[task] = { ...entry, undecided: [...entry.undecided, row] }
  }
  return { ...report, tasks }
}

function without(
  held: ReadonlyMap<string, string>,
  behaviour: string
): ReadonlyMap<string, string> {
  const left = new Map(held)
  left.delete(behaviour)
  return left
}
