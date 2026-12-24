import { rgb, usePalette } from "@/components/dither-kit/palette"
import type { Measure } from "@/components/sift/charts/measure"
import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import { formatPercent } from "@/components/sift/format"
import { ShareBar } from "@/components/sift/ShareBar"
import { SplitBar } from "@/components/sift/SplitBar"
import type { TrialVerdict } from "@/lib/api"
import {
  isGraded,
  type PassRateRange,
  passRateRange,
  shakyTrialIds,
} from "@/lib/data/passRate"
import { rateWarning } from "@/lib/data/trust"

import { measureValue, type TrialGroup, type TrustSettings } from "./chartData"
import type { MeasureId } from "./chartDefinition"
import { PlotRows } from "./PlotRows"

type GroupChartProps = {
  name: string
  groups: TrialGroup[]
  colorOf: (group: TrialGroup) => ChartSeries["color"]
  onOpen?: (groupKey: string) => void
}

/** One bar for each group. Failures have bars of their own, `CheckBars`. */
export function GroupBars({
  name,
  groups,
  colorOf,
  onOpen,
  measureId,
  measure,
  ...trust
}: GroupChartProps &
  TrustSettings & { measureId: MeasureId; measure: Measure }) {
  if (measureId === "pass-rate") {
    return <PassRateBars {...{ name, groups, colorOf, onOpen, ...trust }} />
  }
  const values = groups.map(({ trials }) => measureValue(trials, measureId))
  return (
    <ValueBars
      name={name}
      onOpen={onOpen}
      measure={measure}
      bars={groups.map((group, i) => ({
        key: group.key,
        label: group.label,
        color: colorOf(group),
        value: values[i],
        details: [["trials", String(group.trials.length)]],
      }))}
    />
  )
}

/** Bars from zero to the largest value. A null value has no bar and shows a dash. */
export function ValueBars({
  name,
  bars,
  measure,
  onOpen,
}: {
  name: string
  bars: {
    key: string
    label: string
    color: ChartSeries["color"]
    value: number | null
    /** Shown in the readout after the value itself. */
    details: [string, string][]
  }[]
  measure: Measure
  onOpen?: (key: string) => void
}) {
  const longest = Math.max(0, ...bars.map(({ value }) => value ?? 0)) || 1
  return (
    <PlotRows
      name={name}
      onOpen={onOpen}
      rows={bars.map(({ key, label, color, value, details }) => {
        const figure = value === null ? "–" : measure.format(value)
        const others = details.filter(([detail]) => detail !== measure.name)
        return {
          key,
          label,
          value: figure,
          details: [[measure.name, figure], ...others],
          plot: <Bar share={(value ?? 0) / longest} color={color} />,
        }
      })}
    />
  )
}

function PassRateBars({
  name,
  groups,
  colorOf,
  onOpen,
  ...trust
}: GroupChartProps & TrustSettings) {
  return (
    <PlotRows
      name={name}
      onOpen={onOpen}
      rows={passRateRows(groups, trust).map(({ group, range, ...row }) => ({
        ...row,
        plot: (
          <span className="relative w-full">
            <Bar share={range?.rate ?? 0} color={colorOf(group)} />
            {range && (
              <span
                className="absolute -inset-y-1 bg-text/15"
                style={rangeStyle(range)}
              />
            )}
          </span>
        ),
      }))}
    />
  )
}

/** A dot at each group's pass rate, on a line over the rates shaky trials could lead to. */
export function RangeDots({
  name,
  groups,
  colorOf,
  onOpen,
  ...trust
}: GroupChartProps & TrustSettings) {
  const palette = usePalette()
  return (
    <PlotRows
      name={name}
      onOpen={onOpen}
      axis={["0%", "50%", "100%"]}
      rows={passRateRows(groups, trust).map(({ group, range, ...row }) => {
        const background = rgb(palette[colorOf(group)].fill)
        return {
          ...row,
          plot: range && (
            <>
              <span
                className="absolute h-0.5"
                style={{ background, ...rangeStyle(range) }}
              />
              <span
                className="absolute size-3 -translate-x-1/2 rounded-full"
                style={{ background, left: `${range.rate * 100}%` }}
              />
            </>
          ),
        }
      })}
    />
  )
}

function passRateRows(
  groups: TrialGroup[],
  { summary, threshold }: TrustSettings
) {
  const shakyIds = shakyTrialIds(summary)
  return groups.map((group) => {
    const range = passRateRange(group.trials, shakyIds)
    const rate = range ? formatPercent(range.rate) : "–"
    const details: [string, string][] = [["pass rate", rate]]
    if (range && range.low !== range.high) {
      const [low, high] = [range.low, range.high].map(formatPercent)
      details.push(["could be", `${low} to ${high}`])
    }
    const graded = group.trials.filter(isGraded).length
    details.push(["graded trials", String(graded)])
    return {
      group,
      range,
      key: group.key,
      label: group.label,
      value: rate,
      details,
      warning: rateWarning(group.trials, summary, {
        threshold,
        comparedWith: null,
      }),
    }
  })
}

const rangeStyle = ({ low, high }: PassRateRange) => ({
  left: `${low * 100}%`,
  right: `${(1 - high) * 100}%`,
})

function Bar({ share, color }: { share: number; color: ChartSeries["color"] }) {
  const palette = usePalette()
  // The plot is a flex box, where a bar without a width of its own would have none.
  return (
    <span className="block w-full">
      <ShareBar share={share} color={rgb(palette[color].fill)} size="lg" />
    </span>
  )
}

/** Each group's trials divided by outcome. */
export function OutcomeSplits({
  name,
  groups,
  onOpen,
}: Omit<GroupChartProps, "colorOf">) {
  return (
    <PlotRows
      name={name}
      onOpen={onOpen}
      rows={groups.map(({ key, label, trials }) => {
        const count = (...verdicts: TrialVerdict[]) =>
          trials.filter(({ verdict }) => verdicts.includes(verdict)).length
        const passed = count("pass")
        const undecided = count("uncertain")
        const failed = count("fail")
        const noVerdict = count("error", "ungraded")
        const details: [string, string][] = [
          ["passed", String(passed)],
          ["undecided", String(undecided)],
          ["failed", String(failed)],
        ]
        if (noVerdict > 0) details.push(["no verdict", String(noVerdict)])
        return {
          key,
          label,
          value: `${trials.length} ${trials.length === 1 ? "trial" : "trials"}`,
          details,
          plot: (
            // The row's own target says the same counts.
            <div aria-hidden className="w-full">
              <SplitBar {...{ passed, undecided, failed }} />
            </div>
          ),
        }
      })}
    />
  )
}
