import { type ReactNode, type RefObject, useMemo } from "react"

import { AgentAvatar } from "@/components/sift/AgentAvatar"
import { changeInPoints } from "@/components/sift/changeInPoints"
import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import { leadSeries } from "@/components/sift/charts/leadSeries"
import { MIN_SPOKES, radarConfigs } from "@/components/sift/charts/radarData"
import { RadarView } from "@/components/sift/charts/RadarView"
import { TaskRadar } from "@/components/sift/charts/TaskRadar"
import {
  formatDayTime,
  formatPercent,
  gradingErrors,
  shortBatchId,
  withoutGrade,
} from "@/components/sift/format"
import { GrowingDialog } from "@/components/sift/GrowingDialog"
import { ModelBesideProgram, ProgramName } from "@/components/sift/ModelName"
import { NothingToDraw } from "@/components/sift/NothingToDraw"
import { reasonText } from "@/components/sift/reasonText"
import { SplitLine } from "@/components/sift/SplitLine"
import { TimeRangeControl } from "@/components/sift/TimeRangeControl"
import { TrustMark } from "@/components/sift/TrustMark"
import { useBatchesChart } from "@/components/sift/useBatchesChart"
import { useLineChart } from "@/components/sift/useLineChart"
import { buttonVariants } from "@/components/ui/button"
import type { Summary, TrialListItem } from "@/lib/api"
import { distinctAgents } from "@/lib/data/agents"
import { type Batch, groupByBatch, UNTRACKED } from "@/lib/data/batches"
import { type Currency, formatCost, totalCost } from "@/lib/data/cost"
import { isGraded, suitePassRate } from "@/lib/data/passRate"
import { passRateSeries, type SeriesPoint } from "@/lib/data/series"
import { rateWarning } from "@/lib/data/trust"
import { Link, navigate } from "@/lib/route"
import { useSettings } from "@/lib/settings"
import { cn } from "@/lib/utils"
import { useOverviewBatch } from "@/shell/useOverviewBatch"

import { tasksByShare } from "./configRows"
import {
  type ConfigFigures,
  type LastBatch,
  lastBatchSentence,
} from "./figures"
import { passShares } from "./taskShares"

/** The screens that honour the config filter and show the filters they are under. */
const FULL_VIEWS = [
  { to: "/failures", label: "Open in Failures" },
  {
    to: "/experiments",
    label: "Open in Experiments",
    block: "config.open-in-experiments",
  },
  { to: "/agents", label: "Open in Agents", block: "config.open-in-agents" },
]

export type ConfigDialogData = {
  figures: ConfigFigures
  /** The trials the filters select, of any config. */
  trials: TrialListItem[]
  /** Over the whole eval; says which program and model each agent id is. */
  summary: Summary
  /** The chart styles of the configs shown. */
  series: ChartSeries[]
  currency: Currency
}

/** Everything about one config under the current filters, grown out of its row or tile. */
export function ConfigDialog({
  open,
  onOpenChange,
  originRef,
  ...data
}: ConfigDialogData & {
  open: boolean
  onOpenChange: (open: boolean) => void
  originRef: RefObject<Element | null>
}) {
  const { config } = data.figures
  const { withShownBatch } = useOverviewBatch()
  return (
    <GrowingDialog
      open={open}
      onOpenChange={onOpenChange}
      originRef={originRef}
      title={config}
      fitsContent
    >
      <ConfigDetails {...data} />
      <nav aria-label="Full views" className="flex flex-wrap gap-3">
        {FULL_VIEWS.map(({ to, label, block }) => (
          <Link
            key={to}
            data-block={block}
            to={to}
            filters={withShownBatch({ config })}
            className={buttonVariants({ variant: "secondary" })}
          >
            {label}
          </Link>
        ))}
      </nav>
    </GrowingDialog>
  )
}

function ConfigDetails({
  figures,
  trials,
  summary,
  series,
  currency,
}: ConfigDialogData) {
  const { config } = figures
  const own = useMemo(
    () => trials.filter((trial) => trial.config_slug === config),
    [trials, config]
  )
  // Untracked trials come from any number of runs, so they have no one place in time.
  const points = useMemo(
    () => passRateSeries(own.filter((trial) => trial.batch_id !== null)),
    [own]
  )
  return (
    <div className="@container min-h-0 overflow-y-auto pr-1">
      <div className="grid grid-cols-1 items-start gap-x-8 gap-y-3 @min-[720px]:grid-cols-2 @min-[960px]:grid-cols-4">
        <Section title="Pass rate">
          <PassRateFigure figures={figures} />
        </Section>
        <Section title="Outcomes">
          <Outcomes figures={figures} />
        </Section>
        <Section title="Last batch">
          <LastBatchSummary
            own={own}
            lastBatch={figures.lastBatch}
            summary={summary}
          />
        </Section>
        <Section title="Cost and runs">
          <CostAndRuns own={own} figures={figures} currency={currency} />
        </Section>
        {points.length > 0 && (
          <PassRateByBatch points={points} series={series} figures={figures} />
        )}
        <ByTask config={config} trials={trials} series={series} />
        <Section data-block="config.tasks" title="Trials per task" span="half">
          <Tasks own={own} />
        </Section>
        <Section data-block="config.agents" title="Agents" span="half">
          <Agents own={own} summary={summary} />
        </Section>
      </div>
    </div>
  )
}

/** How much of the widest layout, four columns, a section takes. */
const SPAN = {
  quarter: "",
  half: "@min-[960px]:col-span-2",
  full: "@min-[720px]:col-span-2 @min-[960px]:col-span-4",
}

function Section({
  title,
  span = "quarter",
  controls,
  children,
  "data-block": block,
}: {
  /** The name the prune panel hides the section by. */
  "data-block"?: string
  title: string
  span?: keyof typeof SPAN
  /** At the right of the heading. */
  controls?: ReactNode
  children: ReactNode
}) {
  return (
    <section
      data-block={block}
      className={cn("flex min-w-0 flex-col gap-2", SPAN[span])}
    >
      <header className="flex items-end justify-between gap-4 border-b border-line pb-1">
        <h3 className="text-muted">{title}</h3>
        {controls}
      </header>
      {children}
    </section>
  )
}

/** The config's line over batches, with a time range and the previous batch's rate. */
function PassRateByBatch({
  points,
  series,
  figures: { config, lastBatch },
}: {
  points: SeriesPoint[]
  series: ChartSeries[]
  figures: ConfigFigures
}) {
  const own = useMemo(
    () => series.filter((entry) => entry.config === config),
    [series, config]
  )
  const batches = useBatchesChart({
    points,
    series: own,
    previousRate: lastBatch?.previousRate ?? null,
    previousTrials: lastBatch?.previous.trials.filter(isGraded).length,
  })
  // One config, so there is no series to pick.
  const { range, chart } = useLineChart({ points, series: own, ...batches })
  return (
    <Section
      data-block="config.trend"
      title="Pass rate by batch"
      span="full"
      controls={<TimeRangeControl {...range} />}
    >
      <div className="h-36">{chart}</div>
    </Section>
  )
}

/**
 * The config's radar over the lead's. A config with too few tasks of its own for that shape
 * is drawn alone over every task, so that the dialog always has its radar.
 */
function ByTask({
  config,
  trials,
  series,
}: {
  config: string
  trials: TrialListItem[]
  series: ChartSeries[]
}) {
  const lead = leadSeries(series)?.config ?? config
  const { withShownBatch } = useOverviewBatch()
  // This config first, so that where the two share too few tasks it is the lead that goes.
  const { drawn, skipped } = radarConfigs(
    trials,
    [...new Set([config, lead])],
    2
  )
  const openTask = (task: string) =>
    navigate("/failures", { filters: withShownBatch({ task, config }) })
  return (
    <Section data-block="config.radar" title="By task" span="half">
      <div className="h-80">
        {drawn.includes(config) ? (
          <RadarView
            trials={trials}
            drawable={series.filter((entry) => drawn.includes(entry.config))}
            drawn={drawn}
            skipped={skipped}
            onTaskOpen={openTask}
          />
        ) : (
          <OwnRadar
            series={series.find((entry) => entry.config === config)}
            config={config}
            trials={trials}
            onTaskOpen={openTask}
          />
        )}
      </div>
    </Section>
  )
}

function OwnRadar({
  config,
  series,
  trials,
  onTaskOpen,
}: {
  config: string
  series: ChartSeries | undefined
  trials: TrialListItem[]
  onTaskOpen: (task: string) => void
}) {
  const { tasks, spokesOf } = passShares(trials)
  if (tasks.length < MIN_SPOKES) {
    return (
      <NothingToDraw>
        A radar needs at least {MIN_SPOKES} graded tasks
      </NothingToDraw>
    )
  }
  return (
    <TaskRadar
      spokes={spokesOf(config)}
      series={[{ config, color: series?.color ?? "silver" }]}
      onTaskOpen={onTaskOpen}
    />
  )
}

function PassRateFigure({ figures }: { figures: ConfigFigures }) {
  const { passRate, warning } = figures
  if (!passRate) {
    return <p>No graded trials under these filters.</p>
  }
  const low = formatPercent(passRate.low)
  const high = formatPercent(passRate.high)
  return (
    <>
      <p className="text-4xl font-bold tracking-tighter">
        {formatPercent(passRate.rate)}
      </p>
      {warning && (
        <div className="flex flex-col gap-1">
          {low !== high && (
            <p className="text-undecided">
              Shaky: it could be {low} to {high}.
            </p>
          )}
          <ul aria-label="Why the pass rate is shaky">
            {warning.reasons.map(({ reason, count }) => (
              <li key={reason}>
                <span className="font-mono">{count}</span> {reasonText(reason)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  )
}

function Outcomes({ figures }: { figures: ConfigFigures }) {
  const { passed, undecided, failed, errored, ungraded } = figures
  const counts = [
    `${passed} passed`,
    `${failed} failed`,
    undecided > 0 && `${undecided} undecided`,
    errored > 0 && gradingErrors(errored),
    ungraded > 0 && withoutGrade(ungraded),
  ]
  const split = [
    { outcome: "passed", count: passed, color: "bg-pass" },
    { outcome: "undecided", count: undecided, color: "bg-undecided" },
    { outcome: "failed", count: failed, color: "bg-fail" },
  ]
  return (
    <>
      <p className="font-mono text-xs">{counts.filter(Boolean).join(" · ")}</p>
      {/* Empty when nothing was graded. */}
      <SplitLine data-block="config.outcome-bars" parts={split} />
    </>
  )
}

/** The last graded batch as a sentence, with the times and ids of the two it speaks of. */
function LastBatchSummary({
  own,
  lastBatch,
  summary,
}: {
  own: TrialListItem[]
  lastBatch: LastBatch | null
  summary: Summary
}) {
  const { regressionThreshold } = useSettings().settings
  if (!lastBatch) {
    // Without a comparison, the config's only graded batch is its first. Earlier batches
    // in which nothing was graded do not count.
    const first = groupByBatch(own.filter(isGraded)).findLast(
      ({ id }) => id !== UNTRACKED
    )
    if (!first) return <p className="text-muted">No graded batch yet.</p>
    const warning = rateWarning(first.trials, summary, {
      threshold: regressionThreshold / 100,
      comparedWith: null,
    })
    return (
      <>
        <p className="flex items-center gap-1">
          {lastBatchSentence(suitePassRate(first.trials)!, null)}
          {warning && <TrustMark {...warning} label="first batch" />}
        </p>
        <p className="font-mono text-xs text-muted">{stamp(first)}</p>
      </>
    )
  }
  const { rate, previousRate, batch, previous } = lastBatch
  const { changeWarning } = lastBatch
  const points = changeInPoints(rate, previousRate)
  const sentence = lastBatchSentence(rate, previousRate)
  // The marks wrap with the last word, so that they never stand on a line alone.
  const lastSpace = sentence.lastIndexOf(" ")
  return (
    <>
      <p>
        {points !== 0 && (
          <span
            aria-hidden
            className={cn("mr-1", points > 0 ? "text-pass" : "text-fail")}
          >
            {points > 0 ? "▲" : "▼"}
          </span>
        )}
        {sentence.slice(0, lastSpace + 1)}
        <span className="inline-flex items-center gap-x-1 align-bottom whitespace-nowrap">
          {sentence.slice(lastSpace + 1)}
          {lastBatch.rateWarning && (
            <TrustMark {...lastBatch.rateWarning} label="last batch" />
          )}
          {changeWarning && <TrustMark {...changeWarning} label="change" />}
        </span>
      </p>
      <div className="font-mono text-xs tracking-tight whitespace-nowrap text-muted">
        <p>{stamp(batch)}</p>
        <p>before: {stamp(previous)}</p>
      </div>
    </>
  )
}

const stamp = ({ startedAt, id }: Batch) =>
  `${formatDayTime(startedAt)} · ${shortBatchId(id)}`

function CostAndRuns({
  own,
  figures: { averageCostUsd },
  currency,
}: {
  own: TrialListItem[]
  figures: ConfigFigures
  currency: Currency
}) {
  const total = totalCost(own)
  const batches = groupByBatch(own)
  const tracked = batches.filter(({ id }) => id !== UNTRACKED).length
  const untracked = batches.find(({ id }) => id === UNTRACKED)?.trials.length
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
      <dt className="text-muted">Average per trial</dt>
      <dd className="font-mono">
        {averageCostUsd === null
          ? "not recorded"
          : formatCost(averageCostUsd, currency)}
      </dd>
      {total && (
        <>
          <dt className="text-muted">Total</dt>
          <dd className="font-mono">
            {formatCost(total.usd, currency)}
            {total.recordedTrials < own.length && (
              <span className="block text-xs text-muted">
                over {total.recordedTrials} with a cost
              </span>
            )}
          </dd>
        </>
      )}
      <dt className="text-muted">Trials</dt>
      <dd className="font-mono">{own.length}</dd>
      <dt className="text-muted">Batches</dt>
      <dd className="font-mono">
        {tracked}
        {untracked && `, and ${untracked} untracked trials`}
      </dd>
    </dl>
  )
}

function Tasks({ own }: { own: TrialListItem[] }) {
  const rows = useMemo(() => tasksByShare(own), [own])
  const { withShownBatch } = useOverviewBatch()
  return (
    <ul className="flex flex-col">
      {rows.map(({ task, trials, passed }) => {
        const config = trials[0].config_slug
        const failed = trials.filter(({ verdict }) => verdict === "fail").length
        return (
          <li key={task}>
            <Link
              to="/failures"
              filters={withShownBatch({ config, task })}
              className="flex items-center gap-3 rounded-sm py-1 hover:bg-raised"
            >
              <span title={task} className="min-w-0 flex-1 truncate font-mono">
                {task}
              </span>
              <SplitLine
                className="w-32 shrink-0"
                parts={[
                  { outcome: "passed", count: passed, color: "bg-pass" },
                  { outcome: "failed", count: failed, color: "bg-fail" },
                  // Undecided, errored and ungraded trials leave the track empty.
                  { outcome: "other", count: trials.length - passed - failed },
                ]}
              />
              <span className="w-28 shrink-0 text-right font-mono text-xs text-muted">
                {passed} of {trials.length} passed
              </span>
            </Link>
          </li>
        )
      })}
    </ul>
  )
}

/** One bar split by count. Decoration: the words beside it carry the numbers. */
function Agents({ own, summary }: { own: TrialListItem[]; summary: Summary }) {
  return (
    <ul className="flex flex-col gap-2">
      {distinctAgents(own, summary).map((agent) => (
        <li key={agent.agentId} className="flex items-center gap-3">
          <AgentAvatar agentId={agent.agentId} size={32} />
          <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3">
            <ProgramName program={agent.program} model={agent.model} />
            <span className="text-xs text-muted">{agent.version}</span>
            {agent.model ? (
              <ModelBesideProgram program={agent.program} model={agent.model} />
            ) : (
              "no model"
            )}
          </span>
          <span className="font-mono text-xs text-muted">
            {agent.trials} {agent.trials === 1 ? "trial" : "trials"}
          </span>
        </li>
      ))}
    </ul>
  )
}
