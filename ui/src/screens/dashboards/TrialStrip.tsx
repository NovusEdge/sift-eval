import { scaleLinear } from "d3-scale"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { useChartDimensions } from "@/components/dither-kit/use-chart-dimensions"
import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import { Readout } from "@/components/sift/charts/Readout"
import { formatDay } from "@/components/sift/format"
import type { TrialListItem } from "@/lib/api"
import { type Currency, formatCost } from "@/lib/data/cost"

import { markLanes, type TrialGroup } from "./chartData"
import { PlotRows } from "./PlotRows"
import { nextMarkByPosition, useMarkNavigation } from "./useMarkNavigation"
import { readoutPlace, useReadout } from "./useReadout"

const MARK_SIZE = 10
const LANE_HEIGHT = 8
// Holds all five lanes, so that no mark lies in the row of another group.
const MIN_ROW_HEIGHT = 4 * LANE_HEIGHT + MARK_SIZE + 2

type CostedTrial = TrialListItem & { cost_usd: number }

const hasCost = (trial: TrialListItem): trial is CostedTrial =>
  trial.cost_usd !== null

/** One mark for each trial at its cost, a row for each group. A mark opens its trial. */
export function TrialStrip({
  name,
  groups,
  colorOf,
  currency,
  onTrialOpen,
}: {
  name: string
  groups: TrialGroup[]
  colorOf: (group: TrialGroup) => ChartSeries["color"]
  currency: Currency
  onTrialOpen: (trial: TrialListItem) => void
}) {
  const palette = usePalette()
  const { ref: axisRef, size: plot } = useChartDimensions<HTMLDivElement>()
  const { boxRef, active, readoutTarget } = useReadout()

  const rows = groups.map((group) => ({
    group,
    trials: group.trials
      .filter(hasCost)
      .sort((a, b) => a.cost_usd - b.cost_usd),
  }))
  const shown = rows.flatMap(({ trials }) => trials)
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    shown.map(({ trial_id }) => trial_id),
    nextMarkByPosition
  )
  const withoutCost =
    groups.reduce((sum, { trials }) => sum + trials.length, 0) - shown.length

  const highest = Math.max(0, ...shown.map(({ cost_usd }) => cost_usd)) || 1
  const xScale = scaleLinear([0, highest], [0, 1]).nice()
  const cost = (usd: number) => formatCost(usd, currency)
  const activeRow = rows.find(({ trials }) =>
    trials.some(({ trial_id }) => trial_id === active?.key)
  )
  const activeTrial = activeRow?.trials.find(
    ({ trial_id }) => trial_id === active?.key
  )

  return (
    <div
      ref={boxRef}
      className="relative flex size-full min-h-0 flex-col gap-2"
      {...navigationProps}
    >
      <div className="min-h-0 flex-1">
        <PlotRows
          name={name}
          axis={xScale.domain().map(cost)}
          axisRef={axisRef}
          minRowHeight={MIN_ROW_HEIGHT}
          rows={rows.map(({ group, trials }) => {
            const positions = trials.map((trial) => xScale(trial.cost_usd))
            const lanes = markLanes(positions, MARK_SIZE / (plot.width || 1))
            return {
              key: group.key,
              label: group.label,
              plot: (
                <ul
                  data-mark-row
                  aria-label={group.label}
                  className="absolute inset-0"
                >
                  {trials.map((trial, i) => (
                    <li
                      key={trial.trial_id}
                      data-mark-id={trial.trial_id}
                      className="absolute flex -translate-1/2"
                      style={{
                        left: `${positions[i] * 100}%`,
                        top: `calc(50% + ${lanes[i] * LANE_HEIGHT}px)`,
                      }}
                    >
                      <button
                        type="button"
                        title="Open this trial"
                        aria-label={`Open a trial of ${group.label}: ${trialDetails(trial, cost).join(", ")}`}
                        tabIndex={tabIndexOf(trial.trial_id)}
                        onClick={() => onTrialOpen(trial)}
                        className="cursor-pointer rounded-full border border-surface outline-ring hover:outline-1 focus-visible:z-10 focus-visible:outline-2"
                        style={{
                          width: MARK_SIZE,
                          height: MARK_SIZE,
                          background: rgb(palette[colorOf(group)].fill),
                        }}
                        {...readoutTarget(trial.trial_id)}
                      />
                    </li>
                  ))}
                </ul>
              ),
            }
          })}
        />
      </div>
      {withoutCost > 0 && (
        <p className="font-mono text-xs text-muted">
          {withoutCost} {withoutCost === 1 ? "trial" : "trials"} without a
          recorded cost not shown
        </p>
      )}
      {active && activeRow && activeTrial && (
        <Readout {...readoutPlace(active)} className="w-max">
          <span>{activeRow.group.label}</span>
          {trialDetails(activeTrial, cost).map((detail) => (
            <span key={detail} className="text-muted">
              {detail}
            </span>
          ))}
        </Readout>
      )}
    </div>
  )
}

const VERDICT_TEXT: Record<TrialListItem["verdict"], string> = {
  pass: "passed",
  fail: "failed",
  uncertain: "undecided",
  error: "grading error",
  ungraded: "not graded",
}

const trialDetails = (trial: CostedTrial, cost: (usd: number) => string) => [
  cost(trial.cost_usd),
  VERDICT_TEXT[trial.verdict],
  `${trial.task} with ${trial.config_slug}`,
  formatDay(trial.started_at),
]
