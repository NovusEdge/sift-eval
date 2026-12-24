import { useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import {
  type DecisionList,
  fetchDecisions,
  fetchDefinition,
  fetchUndecided,
  type ListedDecision,
  type UndecidedFilters,
  type UndecidedReport,
} from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import {
  decisionOnLine,
  decisionProgress,
  printable,
  type UndecidedLine,
  undecidedLines,
} from "@/lib/data/undecided"
import { useFilters } from "@/lib/filters"
import { combineAnswers, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

import type { GraderCheck } from "./undecided/CheckOption"
import { DecidedFold } from "./undecided/DecidedFold"
import { Evidence } from "./undecided/Evidence"
import { IncompleteRecords } from "./undecided/IncompleteRecords"
import { LineControls, UndoButton } from "./undecided/LineControls"
import { LineMenu } from "./undecided/LineMenu"
import { Progress } from "./undecided/Progress"
import { UndecidedTable } from "./undecided/UndecidedTable"
import {
  type DecisionChoice,
  useDecisionActions,
  withLine,
} from "./undecided/useDecisionActions"

export function Undecided() {
  const { filters } = useFilters()
  const { from, to, ...namedFilters } = filters
  const serverFilters = { ...namedFilters, ...startTimeRange(from, to) }
  const undecided = useApi(
    () => fetchUndecided(serverFilters),
    [serverFilters],
    { refetchOnFocus: true }
  )
  const decisions = useApi(fetchDecisions, [], { refetchOnFocus: true })
  const actions = useDecisionActions(undecided, decisions)
  const { summary, trials } = useEvalData()
  const { checks, checksProblem } = useGraderChecks(decisions.data?.grader)
  const { data, error, loading } = combineAnswers(undecided, decisions, trials)

  return (
    <ScreenFrame
      title="Undecided"
      loading={loading && <UndecidedSkeleton />}
      error={error}
      data={data}
      empty={
        data &&
        Object.keys(data[0].tasks).length === 0 &&
        // sift leaves trials with an infrastructure error out of this list.
        noTrialsMessage(
          data[2].filter((trial) => trial.status !== "infra_error"),
          []
        )
      }
    >
      {data && (
        // The lines settled during this visit are forgotten when the filters change.
        <UndecidedContent
          key={JSON.stringify(serverFilters)}
          report={data[0]}
          list={data[1]}
          filters={serverFilters}
          actions={actions}
          checks={checks}
          checksProblem={
            checksProblem ?? (summary.data ? null : summary.error?.message)
          }
        />
      )}
    </ScreenFrame>
  )
}

/** The checks of the grader the decisions are for, which `sift serve -g` can set. */
function useGraderChecks(grader: string | undefined) {
  const evalName = useEvalData().summary.data?.suite
  const definition = useApi(
    async () => (evalName ? fetchDefinition(evalName) : null),
    [evalName],
    { refetchOnFocus: true }
  )
  const checks: GraderCheck[] | null =
    definition.data && grader
      ? (definition.data.graders.find(({ name }) => name === grader)?.checks ??
        [])
      : null
  return {
    checks,
    checksProblem: checks ? null : definition.error?.message,
  }
}

function UndecidedContent({
  report,
  list,
  filters,
  actions,
  checks,
  checksProblem = null,
}: {
  report: UndecidedReport
  list: DecisionList
  filters: UndecidedFilters
  actions: ReturnType<typeof useDecisionActions>
  checks: GraderCheck[] | null
  checksProblem?: string | null
}) {
  const [openBehaviour, setOpenBehaviour] = useState<string | null>(null)
  // Kept with their counts, because the server's next list leaves them out.
  const [settledHere, setSettledHere] = useState<
    ReadonlyMap<string, UndecidedLine>
  >(new Map())
  /** A null behaviour stands for the Decided section. */
  const [focusRequest, setFocusRequest] = useState<{
    behaviour: string | null
  } | null>(null)

  const reportWithSettled = [...settledHere.values()]
    .filter((line) => decisionOnLine(line, list.decisions))
    .reduce(withLine, report)
  const { lines, incomplete, trialCount } = undecidedLines(reportWithSettled)

  const decisionsOnLines = new Set(
    lines.map((line) => decisionOnLine(line, list.decisions))
  )
  const openCount = lines.filter(
    (line) => !decisionOnLine(line, list.decisions)
  ).length
  const shownBehaviours = new Set(lines.map((line) => line.behaviour))
  const failuresWithoutLine = [...actions.failures].filter(
    ([behaviour]) => !shownBehaviours.has(behaviour)
  )
  const isWritingOff = actions.readOnlyMessage !== null
  const isDisabled = (behaviour: string) =>
    isWritingOff || actions.pending.has(behaviour)

  const toggle = (behaviour: string) =>
    setOpenBehaviour((open) => (open === behaviour ? null : behaviour))

  function settle(line: UndecidedLine, choice: DecisionChoice) {
    setSettledHere((held) => new Map(held).set(line.behaviour, line))
    void actions
      .settle(line.behaviour, choice)
      .then(() => setFocusRequest({ behaviour: line.behaviour }))
  }

  function undoOnLine(line: UndecidedLine, decision: ListedDecision) {
    void actions
      .undo(decision, line)
      .then(() => setFocusRequest({ behaviour: line.behaviour }))
  }

  function undoUnderDecided(decision: ListedDecision) {
    void actions.undo(decision).then(() => setFocusRequest({ behaviour: null }))
  }

  const lineActions = (line: UndecidedLine) => {
    const decision = decisionOnLine(line, list.decisions)
    return {
      isSettled: decision !== null,
      checks,
      problem: checksProblem,
      disabled: isDisabled(line.behaviour),
      onIgnore: () => settle(line, { ignored: true }),
      onPick: (check: string) => settle(line, { check }),
      onUndo: () => decision && undoOnLine(line, decision),
    }
  }

  const evidence = (line: UndecidedLine) => (
    <Evidence key={line.behaviour} line={line} filters={filters} />
  )

  return (
    <div className="flex shrink-0 flex-col gap-6">
      {actions.readOnlyMessage && (
        <p role="alert" className="text-sm break-words">
          {actions.readOnlyMessage}
        </p>
      )}
      {failuresWithoutLine.map(([behaviour, message]) => (
        <p key={behaviour} role="alert" className="text-sm break-words">
          <span className="font-mono break-all whitespace-pre-wrap">
            {printable(behaviour)}
          </span>
          : {message}
        </p>
      ))}
      <Progress
        progress={decisionProgress(report, lines, list.decisions)}
        openCount={openCount}
        isFiltered={report.unused_decisions === null}
        savedTo={list.saved_decisions_file}
      />
      {lines.length > 0 ? (
        <UndecidedTable
          lines={lines}
          trialCount={trialCount}
          decisions={list.decisions}
          openBehaviour={openBehaviour}
          onToggle={toggle}
          failures={actions.failures}
          renderRow={(line, cells) => (
            <LineMenu name={line.name} {...lineActions(line)}>
              {cells}
            </LineMenu>
          )}
          renderControls={(line) => (
            <LineControls
              {...lineActions(line)}
              focusRequest={
                focusRequest?.behaviour === line.behaviour ? focusRequest : null
              }
            />
          )}
          renderEvidence={evidence}
        />
      ) : (
        <p className="py-10 text-center text-muted">Nothing left to decide.</p>
      )}
      <IncompleteRecords
        lines={incomplete}
        incompleteDirs={report.incomplete_dirs}
        ignoreGlobs={report.custom_ignore_globs}
        openBehaviour={openBehaviour}
        onToggle={toggle}
        renderEvidence={evidence}
      />
      <DecidedFold
        decisions={list.decisions.filter(
          (decision) => !decisionsOnLines.has(decision)
        )}
        staleDecisions={report.stale_decisions}
        unusedBehaviours={report.unused_decisions}
        decisionsFile={list.decisions_file}
        renderUndo={(decision) => (
          <UndoButton
            disabled={isDisabled(decision.behaviour)}
            onClick={() => undoUnderDecided(decision)}
          />
        )}
        focusRequest={focusRequest?.behaviour === null ? focusRequest : null}
      />
    </div>
  )
}

function UndecidedSkeleton() {
  return (
    <div className="flex flex-col gap-6">
      <Skeleton shape="block" height={48} />
      <Skeleton shape="block" height={480} />
      <Skeleton shape="block" height={56} />
    </div>
  )
}
