import { type ReactNode, useEffect, useRef } from "react"

import { formatDay } from "@/components/sift/format"
import type { CoveringDecision, ListedDecision, StaleDecision } from "@/lib/api"
import { isUndoable, printable, type UndecidedLine } from "@/lib/data/undecided"

import { Fold } from "../../failures/Fold"
import { Warning } from "../../failures/Warning"
import { GradedSplit } from "./BlindSpotTable"
import type { FocusRequest } from "./focusRequest"

/**
 * The decided lines that the list does not show as such, then the decisions that cover no
 * line.
 */
export function DecidedFold({
  lines,
  trialCount,
  decisions,
  staleDecisions,
  unusedBehaviours,
  decisionsFile,
  renderUndo,
  focusRequest,
}: {
  lines: UndecidedLine[]
  /** Every trial the filters select, which a bar's length is a share of. */
  trialCount: number
  /** The decisions that cover no line. */
  decisions: ListedDecision[]
  staleDecisions: StaleDecision[]
  /** Behaviours whose decision matches no trial; null when a filter hides that. */
  unusedBehaviours: string[] | null
  /** The path of the hand-edited file. */
  decisionsFile: string
  renderUndo: (decision: CoveringDecision) => ReactNode
  /** Each new object moves the focus into the section, for when an undone row is gone. */
  focusRequest: FocusRequest | null
}) {
  const wrapper = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // The first button is the section's header.
    if (focusRequest?.isWanted()) {
      wrapper.current?.querySelector("button")?.focus()
    }
  }, [focusRequest])
  const staleCount = decisions.filter(({ stale }) => stale).length
  const rowCount = lines.length + decisions.length
  const row = { decisionsFile, renderUndo }

  const summary = (
    <span className="inline-flex items-center gap-4">
      {staleCount > 0 && <Warning>{`${staleCount} covers nothing`}</Warning>}
      {rowCount === 0 ? "none" : rowCount}
    </span>
  )

  return (
    <div ref={wrapper} className="text-sm">
      <Fold title="Decided" summary={summary}>
        {rowCount > 0 ? (
          <ul>
            {lines.map((line) => (
              <DecidedRow
                key={line.behaviour}
                behaviour={line.behaviour}
                decisions={line.decisions}
                {...row}
              >
                <Graded line={line} trialCount={trialCount} />
              </DecidedRow>
            ))}
            {decisions.map((decision) => (
              <DecidedRow
                key={JSON.stringify([
                  decision.source,
                  decision.match,
                  decision.behaviour,
                  decision.tasks,
                ])}
                behaviour={decision.behaviour}
                decisions={[decision]}
                {...row}
              >
                {decision.stale && (
                  <Warning>{whatIsGone(decision, staleDecisions)}</Warning>
                )}
                {!decision.stale &&
                  unusedBehaviours?.includes(decision.behaviour) && (
                    <span className="text-muted">matches no trial</span>
                  )}
              </DecidedRow>
            ))}
          </ul>
        ) : null}
      </Fold>
    </div>
  )
}

function DecidedRow({
  behaviour,
  decisions,
  decisionsFile,
  renderUndo,
  children,
}: {
  behaviour: string
  decisions: CoveringDecision[]
  decisionsFile: string
  renderUndo: (decision: CoveringDecision) => ReactNode
  /** What the row says besides the behaviour and its decisions. */
  children: ReactNode
}) {
  const fileName = decisionsFile.split(/[\\/]/).at(-1) ?? decisionsFile
  const undoable = decisions.filter(isUndoable)
  const isInFile = decisions.some(({ source }) => source === "file")
  return (
    <li
      data-behaviour={behaviour}
      className="flex min-h-12 items-center gap-4 border-t border-line py-2 first:border-t-0"
    >
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-6 gap-y-1">
        <span className="font-mono break-all whitespace-pre-wrap">
          {printable(behaviour)}
        </span>
        {decisions.map((decision) => (
          <Covering
            key={JSON.stringify(decision)}
            behaviour={behaviour}
            decision={decision}
          />
        ))}
        {children}
      </div>
      {undoable.map((decision) => (
        <span key={JSON.stringify(decision)}>{renderUndo(decision)}</span>
      ))}
      {undoable.length === 0 && isInFile && (
        <span
          title={printable(decisionsFile)}
          className="font-mono text-xs text-muted"
        >
          {printable(fileName)}
        </span>
      )}
    </li>
  )
}

/** What one decision says of the row's behaviour. */
function Covering({
  behaviour,
  decision,
}: {
  behaviour: string
  decision: CoveringDecision
}) {
  return (
    <>
      <span className="font-mono break-all text-muted">
        {decision.ignored ? "ignored" : printable(decision.check ?? "")}
      </span>
      {decision.match === "pattern" && decision.behaviour !== behaviour && (
        <span className="text-muted">
          by{" "}
          <span className="font-mono break-all whitespace-pre-wrap">
            {printable(decision.behaviour)}
          </span>
        </span>
      )}
      {decision.tasks && (
        <span className="break-all whitespace-pre-wrap text-muted">
          only in {decision.tasks.map(printable).join(", ")}
        </span>
      )}
      {decision.decided_at && (
        <span className="text-muted">{formatDay(decision.decided_at)}</span>
      )}
    </>
  )
}

function Graded({
  line,
  trialCount,
}: {
  line: UndecidedLine
  trialCount: number
}) {
  const { pass, uncertain, fail } = line.verdicts
  return (
    <span className="flex flex-wrap items-center gap-x-4">
      <span className="font-mono">
        {line.trials} {line.trials === 1 ? "trial" : "trials"}
      </span>
      <span className="w-48">
        <GradedSplit line={line} trialCount={trialCount} />
      </span>
      <span className="text-muted">
        {pass} passed, {uncertain} undecided, {fail} failed
      </span>
    </span>
  )
}

function whatIsGone(
  decision: ListedDecision,
  staleDecisions: StaleDecision[]
): string {
  const tasksOf = (tasks: string[] = []) => [...tasks].sort().join("\n")
  const entry = staleDecisions.find(
    ({ behaviour, check, tasks }) =>
      behaviour === decision.behaviour &&
      check === (decision.check ?? null) &&
      // Two decisions can name one behaviour and check and differ only in their tasks. An
      // older server leaves the tasks out, and then the first such entry has to do.
      (tasks === undefined || tasksOf(tasks) === tasksOf(decision.tasks))
  )
  if (!entry) return "its check or tasks are gone"
  return `${printable(entry.gone)} is not in the eval`
}
