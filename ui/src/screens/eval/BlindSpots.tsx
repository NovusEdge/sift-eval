import { useMemo, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { Pager } from "@/components/sift/Pager"
import { tickedText, usePaged } from "@/components/sift/paging"
import {
  type Decision,
  type DecisionList,
  fetchDecisions,
  fetchDefinition,
  type UndecidedFilters,
  type UndecidedReport,
} from "@/lib/api"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import {
  decisionProgress,
  decisionsByLine,
  decisionsCoveringNothing,
  isSamePlace,
  linesOnScreen,
  linesUnderDecided,
  openTicks,
  printable,
  type UndecidedLine,
  undecidedLines,
  withDecision,
} from "@/lib/data/undecided"
import { combineAnswers, useApi } from "@/lib/useApi"
import { cn } from "@/lib/utils"
import { useEvalData } from "@/shell/evalData"
import { ScreenBody } from "@/shell/ScreenFrame"

import { BlindSpotTable } from "./blindSpots/BlindSpotTable"
import type { GraderCheck } from "./blindSpots/CheckOption"
import { DecidedFold } from "./blindSpots/DecidedFold"
import { Evidence } from "./blindSpots/Evidence"
import type { FocusRequest } from "./blindSpots/focusRequest"
import { IncompleteRecords } from "./blindSpots/IncompleteRecords"
import { LineControls, UndoButton } from "./blindSpots/LineControls"
import { LineMenu } from "./blindSpots/LineMenu"
import { PatternBox } from "./blindSpots/PatternBox"
import { Progress } from "./blindSpots/Progress"
import { SelectionBar } from "./blindSpots/SelectionBar"
import { useCoverage } from "./blindSpots/useCoverage"
import {
  type DecisionChoice,
  useDecisionActions,
} from "./blindSpots/useDecisionActions"
import type { useUndecidedReport } from "./blindSpots/useUndecidedReport"

export function BlindSpots({
  report: undecided,
  filters: serverFilters,
}: ReturnType<typeof useUndecidedReport>) {
  const decisions = useApi(fetchDecisions, [], { refetchOnFocus: true })
  const filtersKey = JSON.stringify(serverFilters)
  const actions = useDecisionActions(undecided, decisions, filtersKey)
  const { summary, trials } = useEvalData()
  const { checks, checksProblem } = useGraderChecks(decisions.data?.grader)
  const { data, error, loading } = combineAnswers(undecided, decisions, trials)
  const list = useMemo(
    () =>
      decisions.data && actions.unlisted.reduce(withDecision, decisions.data),
    [decisions.data, actions.unlisted]
  )

  return (
    <ScreenBody
      loading={loading && <BlindSpotsSkeleton />}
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
      {data && list && (
        // The lines settled during this visit are forgotten when the filters change.
        <BlindSpotsContent
          key={filtersKey}
          report={data[0]}
          list={list}
          filters={serverFilters}
          actions={actions}
          checks={checks}
          checksProblem={printableOrNull(
            checksProblem ?? (summary.data ? null : summary.error?.message)
          )}
        />
      )}
    </ScreenBody>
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

function BlindSpotsContent({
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
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set())
  /** The pattern box's text once typing paused. */
  const [askedPattern, setAskedPattern] = useState("")
  /** `on` is a behaviour, which always has a prefix, or the name of another place. */
  const [focusRequest, setFocusRequest] = useState<
    (FocusRequest & { on: string }) | null
  >(null)

  const {
    lines: openLines,
    decided,
    incomplete,
    trialCount,
  } = useMemo(() => undecidedLines(report), [report])
  const lines = useMemo(
    () => linesOnScreen(openLines, decided, settledHere),
    [openLines, decided, settledHere]
  )
  // Matching saved patterns against every line is too slow to repeat on each draw.
  const onLine = useMemo(
    () => decisionsByLine(lines, list.decisions),
    [lines, list.decisions]
  )

  const paged = usePaged(lines, "blindSpots")
  const onPage = new Set(paged.rows.map((line) => line.behaviour))

  const stillTicked = openTicks(ticked, onLine)
  if (stillTicked !== ticked) setTicked(stillTicked)
  const tickedLines = lines.filter((line) => stillTicked.has(line.behaviour))
  const isSelecting = tickedLines.length > 0
  const countText = tickedText(
    tickedLines.map((line) => line.behaviour),
    onPage
  )

  // Not asked while the box is hidden, or each save of a batch would ask again.
  const coverage = useCoverage(isSelecting ? "" : askedPattern, list.decisions)
  const coveredOpenLines = lines.filter(
    (line) =>
      coverage.covered?.behaviours.has(line.behaviour) &&
      !onLine.get(line.behaviour)
  )
  const marked = new Set(
    (isSelecting ? tickedLines : coveredOpenLines).map((line) => line.behaviour)
  )

  const isCovered = (line: UndecidedLine) =>
    coverage.covered?.behaviours.has(line.behaviour) ?? false
  const coveredHere = paged.rows.filter(isCovered).length
  const isCoveringElsewhere = lines.filter(isCovered).length > coveredHere
  // A line just settled is still open in the report, and its new decision covers nothing there.
  const decisionsOnLines = new Set(onLine.values())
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
  // The pattern box shows its own failure.
  const failuresWithoutLine = [...actions.failures].filter(
    ([behaviour]) => !onPage.has(behaviour) && behaviour !== askedPattern
  )
  const isWritingOff = actions.readOnlyMessage !== null
  const isDisabled = (behaviour: string) =>
    isWritingOff || actions.pending.has(behaviour)

  const toggle = (behaviour: string) =>
    setOpenBehaviour((open) => (open === behaviour ? null : behaviour))

  // A row that mounts again would act on an old focus request and take the focus off the pager.
  const pager = {
    ...paged,
    goTo(page: number) {
      setFocusRequest(null)
      paged.goTo(page)
    },
    resize(size: number) {
      setFocusRequest(null)
      paged.resize(size)
    },
  }

  function tick(behaviours: string[], isTicked: boolean) {
    setTicked((held) => {
      const next = new Set(held)
      for (const behaviour of behaviours) {
        if (isTicked) next.add(behaviour)
        else next.delete(behaviour)
      }
      return next
    })
  }

  /** Keeps lines in their place in the list once they are decided. */
  function hold(settling: UndecidedLine[]) {
    setSettledHere((held) => {
      const next = new Map(held)
      for (const { behaviour, trials } of settling) {
        if (!next.has(behaviour)) next.set(behaviour, trials)
      }
      return next
    })
  }

  function settle(line: UndecidedLine, choice: DecisionChoice) {
    hold([line])
    void actions
      .settle(line.behaviour, choice)
      .then(() => requestFocus(line.behaviour, line.behaviour))
  }

  /** A line that could not be saved stays open, and so keeps its tick. */
  function settleTicked(choice: DecisionChoice) {
    hold(tickedLines)
    void actions
      .settleEach(
        tickedLines.map((line) => line.behaviour),
        choice
      )
      .then(() => requestFocus("selection", "select-all"))
  }

  async function settlePattern(pattern: string, choice: DecisionChoice) {
    hold(coveredOpenLines)
    const isSaved = await actions.settle(pattern, choice, "pattern")
    requestFocus("pattern", "pattern")
    return isSaved
  }

  function undo(decision: Decision, actedOn: string, focusOn: string) {
    void actions.undo(decision).then(() => requestFocus(actedOn, focusOn))
  }

  function requestFocus(actedOn: string, focusOn: string) {
    setFocusRequest({ on: focusOn, isWanted: () => isFocusStillOn(actedOn) })
  }

  function undoUnderDecided(decision: Decision) {
    // With no rows left the section's header is disabled and cannot hold the focus.
    const isAnotherRow = (each: Decision) => !isSamePlace(each, decision)
    const isRowLeft =
      decidedRows.some((line) => line.decisions.some(isAnotherRow)) ||
      looseDecisions.some(isAnotherRow)
    undo(decision, decision.behaviour, isRowLeft ? "decided" : "progress")
  }

  const requestFor = (place: string) =>
    focusRequest?.on === place ? focusRequest : null

  const lineActions = (line: UndecidedLine) => {
    const decision = onLine.get(line.behaviour) ?? null
    return {
      name: line.name,
      isSettled: decision !== null,
      isByPattern: decision?.match === "pattern",
      checks,
      problem: checksProblem,
      // A pattern's undo is under way for every line it covers.
      disabled:
        isDisabled(line.behaviour) ||
        (decision !== null && actions.pending.has(decision.behaviour)),
      onIgnore: () => settle(line, { ignored: true }),
      onPick: (check: string) => settle(line, { check }),
      onUndo: () => decision && undo(decision, line.behaviour, line.behaviour),
    }
  }

  const evidence = (line: UndecidedLine) => (
    <Evidence key={line.behaviour} line={line} filters={filters} />
  )

  return (
    <div className="flex shrink-0 flex-col gap-6">
      {/* Always here, or the first count would not be announced. */}
      <span aria-live="polite" className="sr-only">
        {isSelecting && countText}
      </span>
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
        <div className="flex flex-col gap-2">
          {/* One cell holds both, so that the bar's coming and going moves nothing. */}
          <div className="grid grid-cols-1">
            <div className={cn("[grid-area:1/1]", isSelecting && "invisible")}>
              <PatternBox
                asked={askedPattern}
                onAsk={setAskedPattern}
                coverage={coverage}
                onThisPage={isCoveringElsewhere ? coveredHere : null}
                checks={checks}
                problem={checksProblem}
                disabled={isWritingOff || actions.pending.has(askedPattern)}
                failures={actions.failures}
                focusRequest={requestFor("pattern")}
                onSettle={settlePattern}
              />
            </div>
            {isSelecting && (
              <div className="self-start [grid-area:1/1]">
                <SelectionBar
                  count={tickedLines.length}
                  countText={countText}
                  checks={checks}
                  problem={checksProblem}
                  disabled={tickedLines.some((line) =>
                    isDisabled(line.behaviour)
                  )}
                  onSettle={settleTicked}
                  onClear={() => {
                    setTicked(new Set())
                    requestFocus("selection", "select-all")
                  }}
                />
              </div>
            )}
          </div>
          <BlindSpotTable
            ticked={ticked}
            onTick={tick}
            isTickingOff={isDisabled}
            marked={marked}
            markNote={isSelecting ? null : "covered by the pattern"}
            onNothingToTick={() => requestFocus("selection", "progress")}
            selectAllFocus={requestFor("select-all")}
            lines={paged.rows}
            trialCount={trialCount}
            onLine={onLine}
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
          <Pager paged={pager} />
        </div>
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
            isByPattern={decision.match === "pattern"}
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

function BlindSpotsSkeleton() {
  return (
    <div className="flex flex-col gap-6">
      <Skeleton shape="block" height={48} />
      <Skeleton shape="block" height={480} />
      <Skeleton shape="block" height={56} />
    </div>
  )
}
