import { type ReactNode, useEffect, useRef } from "react"

import { formatDay } from "@/components/sift/format"
import type { ListedDecision, StaleDecision } from "@/lib/api"
import { printable } from "@/lib/data/undecided"

import { Fold } from "../failures/Fold"
import { Warning } from "../failures/Warning"

/** The decisions that no line of the list shows. */
export function DecidedFold({
  decisions,
  staleDecisions,
  unusedBehaviours,
  decisionsFile,
  renderUndo,
  focusRequest,
}: {
  decisions: ListedDecision[]
  staleDecisions: StaleDecision[]
  /** Behaviours whose decision matches no trial; null when a filter hides that. */
  unusedBehaviours: string[] | null
  /** The path of the hand-edited file. */
  decisionsFile: string
  renderUndo?: (decision: ListedDecision) => ReactNode
  /** Each new object moves the focus into the section, for when an undone row is gone. */
  focusRequest?: object | null
}) {
  const wrapper = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // The first button is the section's header.
    if (focusRequest) wrapper.current?.querySelector("button")?.focus()
  }, [focusRequest])
  const staleCount = decisions.filter(({ stale }) => stale).length
  const fileName = decisionsFile.split(/[\\/]/).at(-1) ?? decisionsFile

  const summary = (
    <span className="inline-flex items-center gap-4">
      {staleCount > 0 && <Warning>{`${staleCount} covers nothing`}</Warning>}
      {decisions.length === 0 ? "none" : decisions.length}
    </span>
  )

  return (
    <div ref={wrapper} className="text-sm">
      <Fold title="Decided" summary={summary}>
        {decisions.length > 0 ? (
          <ul>
            {decisions.map((decision) => (
              <li
                key={JSON.stringify([
                  decision.source,
                  decision.match,
                  decision.behaviour,
                  decision.tasks,
                ])}
                className="flex min-h-12 items-center gap-4 border-t border-line py-2 first:border-t-0"
              >
                <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-6 gap-y-1">
                  <span className="font-mono break-all whitespace-pre-wrap">
                    {printable(decision.behaviour)}
                  </span>
                  <span className="font-mono break-all text-muted">
                    {decision.ignored
                      ? "ignored"
                      : printable(decision.check ?? "")}
                  </span>
                  {decision.tasks && (
                    <span className="break-all whitespace-pre-wrap text-muted">
                      only in {decision.tasks.map(printable).join(", ")}
                    </span>
                  )}
                  {decision.decided_at && (
                    <span className="text-muted">
                      {formatDay(decision.decided_at)}
                    </span>
                  )}
                  {decision.stale && (
                    <Warning>{whatIsGone(decision, staleDecisions)}</Warning>
                  )}
                  {!decision.stale &&
                    unusedBehaviours?.includes(decision.behaviour) && (
                      <span className="text-muted">matches no trial</span>
                    )}
                </div>
                {decision.source === "saved" ? (
                  renderUndo?.(decision)
                ) : (
                  <span
                    title={printable(decisionsFile)}
                    className="font-mono text-xs text-muted"
                  >
                    {printable(fileName)}
                  </span>
                )}
              </li>
            ))}
          </ul>
        ) : null}
      </Fold>
    </div>
  )
}

function whatIsGone(
  decision: ListedDecision,
  staleDecisions: StaleDecision[]
): string {
  const entry = staleDecisions.find(
    ({ behaviour, check }) =>
      behaviour === decision.behaviour && check === (decision.check ?? null)
  )
  if (!entry) return "its check or tasks are gone"
  return `${printable(entry.gone)} is not in the eval`
}
