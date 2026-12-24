import { useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import {
  type DecisionList,
  fetchDecisions,
  fetchUndecided,
  type UndecidedReport,
} from "@/lib/api"
import {
  decisionOnLine,
  decisionProgress,
  undecidedLines,
} from "@/lib/data/undecided"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import { useFilters } from "@/lib/filters"
import { combineAnswers, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { DecidedFold } from "./undecided/DecidedFold"
import { IncompleteRecords } from "./undecided/IncompleteRecords"
import { Progress } from "./undecided/Progress"
import { UndecidedTable } from "./undecided/UndecidedTable"

export function Undecided() {
  const { filters } = useFilters()
  const { from, to, task, config, batch, experiment, agent } = filters
  const serverFilters = { task, config, batch, experiment, agent }
  const undecided = useApi(
    () => fetchUndecided(serverFilters),
    [serverFilters],
    { refetchOnFocus: true }
  )
  const decisions = useApi(fetchDecisions, [], { refetchOnFocus: true })
  const { data, error, loading } = combineAnswers(
    undecided,
    decisions,
    useEvalData().trials
  )

  return (
    <ScreenFrame
      title="Undecided"
      showDates={false}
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
        <UndecidedContent
          report={data[0]}
          list={data[1]}
          hasDates={Boolean(from || to)}
        />
      )}
    </ScreenFrame>
  )
}

function UndecidedContent({
  report,
  list,
  hasDates,
}: {
  report: UndecidedReport
  list: DecisionList
  hasDates: boolean
}) {
  const [openBehaviour, setOpenBehaviour] = useState<string | null>(null)
  const toggle = (behaviour: string) =>
    setOpenBehaviour((open) => (open === behaviour ? null : behaviour))
  const { lines, incomplete, trialCount } = undecidedLines(report)

  const decisionsOnLines = new Set(
    lines.map((line) => decisionOnLine(line, list.decisions))
  )
  const openCount = lines.filter(
    (line) => !decisionOnLine(line, list.decisions)
  ).length

  return (
    <div className="flex shrink-0 flex-col gap-6">
      {hasDates && (
        <p className="text-sm text-muted">The list covers all dates.</p>
      )}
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
      />
      <DecidedFold
        decisions={list.decisions.filter(
          (decision) => !decisionsOnLines.has(decision)
        )}
        staleDecisions={report.stale_decisions}
        unusedBehaviours={report.unused_decisions}
        decisionsFile={list.decisions_file}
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
