import type { ReactNode } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchSummary, type Summary, type TrialListItem } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { noTrialsMessage } from "@/lib/data/noTrialsMessage"
import { useFilters } from "@/lib/filters"
import { combineAnswers, useApi } from "@/lib/useApi"
import { useEvalData } from "@/shell/evalData"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { ByCheckTile, ConsistencyTile } from "./failures/FailureTiles"
import { FindingsTile } from "./failures/FindingsTile"
import { TaskTable } from "./failures/TaskTable"
import { useShownTrials } from "./failures/useShownTrials"

export function Failures() {
  const { filters } = useFilters()
  const { experiment, batch, agent, from, to } = filters
  const serverFilters = {
    experiment,
    batch,
    agent,
    ...startTimeRange(from, to),
  }
  const summary = useApi(() => fetchSummary(serverFilters), [serverFilters], {
    refetchOnFocus: true,
  })
  const shownTrials = useShownTrials()
  const { data, error, loading } = combineAnswers(
    shownTrials,
    summary,
    useEvalData().trials
  )

  return (
    <ScreenFrame
      title="Failures"
      loading={loading && <FailuresSkeleton />}
      error={error}
      data={data}
      empty={data && noTrialsMessage(data[2], data[0])}
    >
      {data && (
        <FailuresBody
          trials={data[0]}
          summary={data[1]}
          ofEveryConfig={shownTrials.ofEveryConfig ?? data[0]}
        />
      )}
    </ScreenFrame>
  )
}

export function FailuresBody({
  trials,
  summary,
  ofEveryConfig,
}: {
  trials: TrialListItem[]
  summary: Summary
  ofEveryConfig: TrialListItem[]
}) {
  return (
    <Layout>
      <FindingsTile trials={trials} summary={summary} />
      <TaskTable trials={trials} />
      <SideBySide>
        <ByCheckTile summary={summary} />
        <ConsistencyTile trials={ofEveryConfig} />
      </SideBySide>
    </Layout>
  )
}

export function FailuresSkeleton() {
  return (
    <Layout>
      <Skeleton shape="block" height={440} />
      <Skeleton shape="block" height={530} />
      <SideBySide>
        <Skeleton shape="block" height={240} />
        <Skeleton shape="block" height={240} />
      </SideBySide>
    </Layout>
  )
}

/** A column that the screen scrolls, as high as what it holds. */
function Layout({ children }: { children: ReactNode }) {
  return <div className="@container flex flex-col gap-4">{children}</div>
}

function SideBySide({ children }: { children: ReactNode }) {
  // Each tile is as high as its own lines: Consistency has a row per config and can be far
  // longer than By check.
  return (
    <div className="grid items-start gap-4 @min-[880px]:grid-cols-2">
      {children}
    </div>
  )
}
