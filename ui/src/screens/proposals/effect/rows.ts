import type { ProposalPreview, VerdictChange } from "@/lib/api"

export type Passes = {
  compared: number
  before: number
  after: number
  lost: number
  gained: number
}

export type TaskRow = {
  task: string
  changes: VerdictChange[]
  /** Null for a preview saved before sift counted the compared trials of each task. */
  passes: Passes | null
}

function grouped(
  changes: readonly VerdictChange[],
  keyOf: (change: VerdictChange) => string
): [string, VerdictChange[]][] {
  const groups = new Map<string, VerdictChange[]>()
  for (const change of changes) {
    const group = groups.get(keyOf(change))
    if (group) group.push(change)
    else groups.set(keyOf(change), [change])
  }
  return [...groups].sort(
    ([nameA, a], [nameB, b]) =>
      b.length - a.length || nameA.localeCompare(nameB)
  )
}

/** A row for each task with a changed verdict, the most changed first. */
export function taskRows(
  changes: readonly VerdictChange[],
  perTask: ProposalPreview["per_task"]
): TaskRow[] {
  return grouped(changes, (change) => change.task).map(([task, ofTask]) => {
    const count = perTask.find((entry) => entry.task === task)
    if (!count) return { task, changes: ofTask, passes: null }
    const lost = ofTask.filter((change) => change.before === "pass").length
    const gained = ofTask.filter((change) => change.after === "pass").length
    return {
      task,
      changes: ofTask,
      passes: {
        compared: count.compared,
        before: count.passing,
        after: count.passing - lost + gained,
        lost,
        gained,
      },
    }
  })
}

export function trialsByConfig(changes: readonly VerdictChange[]) {
  return grouped(changes, (change) => change.config_slug).map(
    ([config, ofConfig]) => ({ config, changes: ofConfig })
  )
}
