import type { ReactNode } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchSummary } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { combineAnswers, useApi } from "@/lib/useApi"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { ByCheckTile, ConsistencyTile } from "./failures/FailureTiles"
import { TaskGrid } from "./failures/TaskGrid"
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
  const { data, error, loading } = combineAnswers(useShownTrials(), summary)
  const hasFilters = Object.keys(filters).length > 0

  return (
    <ScreenFrame
      title="Failures"
      loading={loading && <FailuresSkeleton />}
      error={error}
      data={data}
      empty={
        data?.[0].length === 0 &&
        (hasFilters
          ? "No trials match these filters."
          : "No trials yet. sift run records them.")
      }
    >
      {data && (
        <Layout>
          <TaskGrid trials={data[0]} />
          <ByCheckTile summary={data[1]} />
          <ConsistencyTile trials={data[0]} />
        </Layout>
      )}
    </ScreenFrame>
  )
}

function FailuresSkeleton() {
  return (
    <Layout>
      <Skeleton shape="block" height="100%" className="min-h-120" />
      <Skeleton shape="block" height="100%" className="min-h-64" />
      <Skeleton shape="block" height="100%" className="min-h-64" />
    </Layout>
  )
}

/** The grid beside the two tiles, or above them where the three do not fit side by side. */
function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="@container min-h-0 flex-1">
      <div className="grid grid-cols-2 gap-4 pb-10 *:first:col-span-2 @min-[1080px]:h-full @min-[1080px]:min-h-140 @min-[1080px]:grid-cols-[minmax(0,1fr)_360px] @min-[1080px]:grid-rows-[4fr_3fr] @min-[1080px]:pb-0 @min-[1080px]:*:first:col-span-1 @min-[1080px]:*:first:row-span-2">
        {children}
      </div>
    </div>
  )
}
