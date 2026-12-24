import { useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import {
  type Decision,
  type DecisionList,
  fetchDecisions,
  fetchDefinition,
  fetchUndecided,
  type UndecidedFilters,
  type UndecidedReport,
} from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import {
  decisionOnLine,
  decisionProgress,
  decisionsCoveringNothing,
  isSamePlace,
  linesOnScreen,
  linesUnderDecided,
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
import type { FocusRequest } from "./undecided/focusRequest"
import { IncompleteRecords } from "./undecided/IncompleteRecords"
import { LineControls, UndoButton } from "./undecided/LineControls"
import { LineMenu } from "./undecided/LineMenu"
import { Progress } from "./undecided/Progress"
import { UndecidedTable } from "./undecided/UndecidedTable"
import {
  type DecisionChoice,
  useDecisionActions,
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
  const filtersKey = JSON.stringify(serverFilters)
  const actions = useDecisionActions(undecided, decisions, filtersKey)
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
          key={filtersKey}
          report={data[0]}
          list={data[1]}
          filters={serverFilters}
          actions={actions}
          checks={checks}
          checksProblem={printableOrNull(
            checksProblem ?? (summary.data ? null : summary.error?.message)
          )}
        />
      )}
    </ScreenFrame>
  )
}

function printableOrNull(message: string | null | undefined): string | null {
  return message ? printable(message) : null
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
  /** The trials each line settled during this visit showed when it was settled. */
  const [settledHere, setSettledHere] = useState<ReadonlyMap<string, number>>(
    new Map()
  )
  /** `on` is a behaviour, which always has a prefix, or one of the two other places. */
  const [focusRequest, setFocusRequest] = useState<
    (FocusRequest & { on: string }) | null
  >(null)

  const {
    lines: openLines,
    decided,
    incomplete,
    trialCount,
  } = undecidedLines(report)
  const lines = linesOnScreen(openLines, decided, settledHere)

  const shownBehaviours = new Set(lines.map((line) => line.behaviour))
  // A line just settled is still open in the report, and its new decision covers nothing there.
  const decisionsOnLines = new Set(
    lines.map((line) => decisionOnLine(line, list.decisions))
  )
  const decidedRows = linesUnderDecided(openLines, lines, decided)
  const looseDecisions = decisionsCoveringNothing(
    list.decisions,
    decided
  ).filter((decision) => !decisionsOnLines.has(decision))
  // An undone line's row stays until the report answers, though the list no longer holds it.
  const isUndone = (decision: Decision) =>
    !list.decisions.some(
      (each) => each.source === "saved" && isSamePlace(each, decision)
    )
  const failuresWithoutLine = [...actions.failures].filter(
    ([behaviour]) => !shownBehaviours.has(behaviour)
  )
  const isWritingOff = actions.readOnlyMessage !== null
  const isDisabled = (behaviour: string) =>
    isWritingOff || actions.pending.has(behaviour)

  const toggle = (behaviour: string) =>
    setOpenBehaviour((open) => (open === behaviour ? null : behaviour))

  function settle(line: UndecidedLine, choice: DecisionChoice) {
    const { behaviour, trials } = line
    setSettledHere((held) =>
      held.has(behaviour) ? held : new Map(held).set(behaviour, trials)
    )
    void actions
      .settle(behaviour, choice)
      .then(() => requestFocus(behaviour, behaviour))
  }

  function undo(decision: Decision, focusOn: string) {
    void actions
      .undo(decision)
      .then(() => requestFocus(decision.behaviour, focusOn))
  }

  function requestFocus(actedOn: string, focusOn: string) {
    setFocusRequest({ on: focusOn, isWanted: () => isFocusStillOn(actedOn) })
  }

  function undoUnderDecided(decision: Decision) {
    // With no rows left the section's header is disabled and cannot hold the focus.
    const isLastRow = decidedRows.length + looseDecisions.length === 1
    undo(decision, isLastRow ? "progress" : "decided")
  }

  const requestFor = (place: string) =>
    focusRequest?.on === place ? focusRequest : null

  const lineActions = (line: UndecidedLine) => {
    const decision = decisionOnLine(line, list.decisions)
    return {
      name: line.name,
      isSettled: decision !== null,
      checks,
      problem: checksProblem,
      disabled: isDisabled(line.behaviour),
      onIgnore: () => settle(line, { ignored: true }),
      onPick: (check: string) => settle(line, { check }),
      onUndo: () => decision && undo(decision, line.behaviour),
    }
  }

  const evidence = (line: UndecidedLine) => (
    <Evidence key={line.behaviour} line={line} filters={filters} />
  )

  return (
    <div className="flex shrink-0 flex-col gap-6">
      {actions.readOnlyMessage && (
        <p role="alert" className="text-sm break-words">
          {printable(actions.readOnlyMessage)}
        </p>
      )}
      {failuresWithoutLine.map(([behaviour, message]) => (
        <p key={behaviour} role="alert" className="text-sm break-words">
          <span className="font-mono break-all whitespace-pre-wrap">
            {printable(behaviour)}
          </span>
          : {printable(message)}
        </p>
      ))}
      <Progress
        progress={decisionProgress(openLines, decided)}
        savedTo={list.saved_decisions_file}
        focusRequest={requestFor("progress")}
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
            <LineMenu behaviour={line.behaviour} {...lineActions(line)}>
              {cells}
            </LineMenu>
          )}
          renderControls={(line) => (
            <LineControls
              {...lineActions(line)}
              focusRequest={requestFor(line.behaviour)}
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
        lines={decidedRows}
        trialCount={trialCount}
        decisions={looseDecisions}
        staleDecisions={report.stale_decisions}
        unusedBehaviours={report.unused_decisions}
        decisionsFile={list.decisions_file}
        renderUndo={(decision) => (
          <UndoButton
            name={printable(decision.behaviour)}
            disabled={isDisabled(decision.behaviour) || isUndone(decision)}
            onClick={() => undoUnderDecided(decision)}
          />
        )}
        focusRequest={requestFor("decided")}
      />
    </div>
  )
}

/**
 * False once the person has put the focus outside the row they acted on. A focus that was
 * lost, as it is when the focused control goes or is disabled, is still on it.
 */
function isFocusStillOn(behaviour: string): boolean {
  const focused = document.activeElement
  if (!focused || focused === document.body) return true
  if (focused.matches(":disabled")) return true
  const row = focused.closest("[data-behaviour]")
  return row?.getAttribute("data-behaviour") === behaviour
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
