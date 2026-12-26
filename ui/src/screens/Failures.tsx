import type { ReactNode } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import type { Summary, TrialListItem } from "@/lib/api"

import { ByCheckTile, ConsistencyTile } from "./failures/FailureTiles"
import { FindingsTile } from "./failures/FindingsTile"
import { TaskTable } from "./failures/TaskTable"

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
