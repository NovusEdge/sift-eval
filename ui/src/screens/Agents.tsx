import { useMemo, useRef, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { Pager } from "@/components/sift/Pager"
import { usePaged } from "@/components/sift/paging"
import { fetchTrials, type Summary, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import { type Filters, useFilters } from "@/lib/filters"
import { useSettings } from "@/lib/settings"
import { type ApiState, combineAnswers, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { useRunningIds } from "@/shell/runs"
import { ScreenBody, ScreenFrame } from "@/shell/ScreenFrame"

import { AgentGrid } from "./agents/AgentGrid"
import { agentRows, type OpenAgent } from "./agents/agentRows"
import { AgentsToolbar } from "./agents/AgentsToolbar"
import { AgentTable } from "./agents/AgentTable"
import { matchesQuery } from "./agents/matchesQuery"
import { useAgentsView } from "./agents/useAgentsView"
import { ConfigDialog } from "./overview/ConfigDialog"
import { useConfigFigures } from "./overview/useConfigFigures"

const SKELETON = <Skeleton shape="block" height={400} />
/** One array for every render without trials, so that what is worked out from it is kept. */
const NO_TRIALS: TrialListItem[] = []

export function Agents() {
  // The summary only describes agents and names shaky trials, and no filter changes either.
  const { summary, trials: evalTrials } = useEvalData()
  const { filters } = useFilters()
  const { from, to, ...namedFilters } = filters
  const serverFilters = { ...namedFilters, ...startTimeRange(from, to) }
  const trials = useApi(() => fetchTrials(serverFilters), [serverFilters], {
    refetchOnFocus: true,
  })
  // The filtered trials stay out of the frame's states: they load anew on each filter change,
  // and the toolbar that made the change has to stay mounted.
  const { data, error, loading } = combineAnswers(summary, evalTrials)

  return (
    <ScreenFrame
      title="Agents"
      showFilters={false}
      loading={loading && SKELETON}
      error={error ?? (trials.data ? trials.error : null)}
      data={data}
      empty={data && noTrialsMessage(data[1], data[1])}
    >
      {data && (
        <AgentList
          summary={data[0]}
          evalTrials={data[1]}
          trials={trials}
          filters={filters}
        />
      )}
    </ScreenFrame>
  )
}

function AgentList({
  summary,
  evalTrials,
  trials,
  filters,
}: {
  summary: Summary
  /** Every trial of the eval, whatever the filters. */
  evalTrials: TrialListItem[]
  trials: ApiState<TrialListItem[]>
  filters: Filters
}) {
  const { regressionThreshold } = useSettings().settings
  const [query, setQuery] = useState("")
  const [view, setView] = useAgentsView()
  const { task, config } = filters
  const running = useRunningIds()
  const rows = useMemo(() => {
    // A previous batch is comparable only over the same task and config.
    const baseline = evalTrials.filter(
      (trial) =>
        (!task || trial.task === task) &&
        (!config || trial.config_slug === config)
    )
    return agentRows(
      trials.data ?? [],
      baseline,
      summary,
      regressionThreshold / 100,
      running
    )
  }, [
    trials.data,
    evalTrials,
    summary,
    task,
    config,
    regressionThreshold,
    running,
  ])
  const shown = rows.filter((row) => matchesQuery(row.agent, query))

  const shownTrials = trials.data ?? NO_TRIALS
  const { figures, series } = useConfigFigures({
    summary,
    evalTrials,
    trials: shownTrials,
  })
  // The config stays while its dialog is closed, for the closing animation.
  const [opening, setOpening] = useState({ config: "", isOpen: false })
  const originRef = useRef<Element | null>(null)
  const opened = figures.find(({ config }) => config === opening.config)
  const openAgent: OpenAgent = (agent, origin) => {
    originRef.current = origin
    // An agent mostly runs under one config. With several, the dialog is its first one's.
    setOpening({ config: agent.configs[0], isOpen: true })
  }
  const resetKey = JSON.stringify([query, filters])
  const listPage = usePaged(shown, "agentsList", resetKey)
  const gridPage = usePaged(shown, "agentsGrid", resetKey)

  const body = (
    <ScreenBody
      loading={trials.loading && SKELETON}
      // With data, a failed refetch is the frame's line.
      error={trials.data ? null : trials.error}
      data={trials.data}
      empty={
        trials.data &&
        (noTrialsMessage(evalTrials, trials.data) ||
          (shown.length === 0 && `No agent matches "${query}"`))
      }
    >
      {view === "list" ? (
        <>
          <AgentTable rows={listPage.rows} onOpen={openAgent} />
          <Pager paged={listPage} className="border-t border-line px-6 py-3" />
        </>
      ) : (
        <div className="flex flex-col gap-4">
          <AgentGrid rows={gridPage.rows} onOpen={openAgent} />
          <Pager paged={gridPage} sizeLabel="Cards per page" />
        </div>
      )}
    </ScreenBody>
  )
  const content =
    shown.length > 0 ? body : <div className="flex flex-col py-10">{body}</div>

  const isList = view === "list"

  // One tree for both views: a toolbar that remounts loses the focus on its view switch.
  return (
    <div
      className={
        isList
          ? "overflow-clip rounded-xl border border-line bg-surface"
          : "flex flex-col gap-4"
      }
    >
      <div className={isList ? "border-b border-line px-6 py-3" : undefined}>
        <AgentsToolbar
          query={query}
          onQueryChange={setQuery}
          view={view}
          onViewChange={setView}
        />
      </div>
      {content}
      {opened && (
        <ConfigDialog
          key={opened.config}
          open={opening.isOpen}
          onOpenChange={(isOpen) =>
            setOpening({ config: opened.config, isOpen })
          }
          originRef={originRef}
          figures={opened}
          trials={shownTrials}
          summary={summary}
          series={series}
        />
      )}
    </div>
  )
}
