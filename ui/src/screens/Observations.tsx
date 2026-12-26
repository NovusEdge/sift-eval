import { fetchUndecided } from "@/lib/api"
import { startTimeRange } from "@/lib/data/dateRange"
import { useFilters } from "@/lib/filters"
import { useApi } from "@/lib/useApi"
import { useOverviewBatch } from "@/shell/useOverviewBatch"

import { BlindSpots } from "./eval/BlindSpots"
import { FailuresBody, FailuresSkeleton } from "./Failures"
import { IntentCard } from "./observations/IntentCard"
import { RoundsCard } from "./observations/RoundsCard"
import { OverviewScreen } from "./Overview"

export function Observations() {
  return (
    <OverviewScreen
      title="Observations"
      before={<IntentCard />}
      afterSkeleton={<FailuresSkeleton />}
      after={({ trials, ofEveryConfig, summary, summaryError }) => (
        <>
          <RoundsCard grader={summary?.grader} />
          {summary ? (
            <FailuresBody
              trials={trials}
              summary={summary}
              ofEveryConfig={ofEveryConfig}
            />
          ) : (
            // The screen says why a summary failed, and a skeleton would never end.
            !summaryError && (
              <div role="status" aria-label="Loading">
                <FailuresSkeleton />
              </div>
            )
          )}
          <BlindSpotsSection />
        </>
      )}
    />
  )
}

function BlindSpotsSection() {
  // Not the app's report, which knows no newest batch: the whole screen is of one batch.
  const { batch } = useOverviewBatch()
  const { from, to, ...namedFilters } = useFilters().filters
  const filters = { ...namedFilters, batch, ...startTimeRange(from, to) }
  const report = useApi(() => fetchUndecided(filters), [filters], {
    refetchOnFocus: true,
  })
  return (
    <section aria-labelledby="blind-spots" className="flex flex-col gap-4">
      <h2 id="blind-spots" className="text-lg font-medium">
        Blind spots
      </h2>
      <BlindSpots report={report} filters={filters} toDecide={null} />
    </section>
  )
}
