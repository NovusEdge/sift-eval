import { Skeleton } from "@/components/fabricui/skeleton"
import type { EvalEntry } from "@/lib/api"
import { byLastRun } from "@/lib/data/evalList"
import { useSettingsFiles } from "@/lib/settingsFile"
import type { ApiState } from "@/lib/useApi"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { EvalCard } from "./home/EvalCard"

const GRID = "grid grid-cols-[repeat(auto-fill,minmax(22rem,1fr))] gap-4"

export function Home({ evals }: { evals: ApiState<EvalEntry[]> }) {
  // No eval's settings here, only the person's.
  useSettingsFiles(undefined)
  return (
    <ScreenFrame
      title="Evals"
      showFilters={false}
      error={evals.error}
      data={evals.data}
      loading={evals.loading && <CardSkeletons />}
      empty={evals.data?.length === 0 && "No evals"}
    >
      <div className={GRID}>
        {byLastRun(evals.data ?? []).map((entry) => (
          <EvalCard key={entry.path} entry={entry} />
        ))}
      </div>
    </ScreenFrame>
  )
}

function CardSkeletons() {
  return (
    <div className={GRID}>
      {[0, 1, 2].map((card) => (
        <Skeleton key={card} shape="block" height={288} />
      ))}
    </div>
  )
}
