import { type ReactNode, type RefObject, useMemo } from "react"

import { AgentAvatar } from "@/components/sift/AgentAvatar"
import { ChangeArrow } from "@/components/sift/ChangeArrow"
import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import { useMarkNavigation } from "@/components/sift/charts/useMarkNavigation"
import {
  batchLabel,
  formatDayTime,
  formatPercent,
  gradingErrors,
  withoutGrade,
} from "@/components/sift/format"
import { GrowingDialog } from "@/components/sift/GrowingDialog"
import { ModelName, ProgramName } from "@/components/sift/ModelName"
import { newestMarks, NotDrawnCount } from "@/components/sift/newestMarks"
import { reasonText } from "@/components/sift/reasonText"
import { SplitBar } from "@/components/sift/SplitBar"
import { TimeRangeControl } from "@/components/sift/TimeRangeControl"
import { TrustMark } from "@/components/sift/TrustMark"
import { useBatchesChart } from "@/components/sift/useBatchesChart"
import { useLineChart } from "@/components/sift/useLineChart"
import { VerdictMark } from "@/components/sift/VerdictMark"
import { buttonVariants } from "@/components/ui/button"
import type { Summary, TrialListItem } from "@/lib/api"
import { distinctAgents } from "@/lib/data/agents"
import { type Batch, groupByBatch, UNTRACKED } from "@/lib/data/batches"
import { type Currency, formatCost, totalCost } from "@/lib/data/cost"
import { failuresGrid } from "@/lib/data/grid"
import { isGraded } from "@/lib/data/passRate"
import { passRateSeries, type SeriesPoint } from "@/lib/data/series"
import { Link, navigate, trialPath } from "@/lib/route"
import { cn } from "@/lib/utils"
import { nextMark } from "@/screens/failures/nextMark"

import type { ConfigFigures, LastBatch } from "./figures"

/** The screens that honour the config filter and show the filters they are under. */
const FULL_VIEWS = [
  { to: "/failures", label: "Open in Failures" },
  { to: "/experiments", label: "Open in Experiments" },
  { to: "/agents", label: "Open in Agents" },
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
        {FULL_VIEWS.map(({ to, label }) => (
          <Link
            key={to}
            to={to}
            filters={{ config }}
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
          {figures.lastBatch ? (
            <LastBatchComparison lastBatch={figures.lastBatch} />
          ) : (
            <p className="text-muted">
              No graded batch with an earlier one to compare.
            </p>
          )}
        </Section>
        <Section title="Cost and runs">
          <CostAndRuns own={own} figures={figures} currency={currency} />
        </Section>
        {points.length > 0 && (
          <PassRateByBatch points={points} series={series} figures={figures} />
        )}
        <Section title="Tasks, worst first" span="half">
          <Tasks own={own} />
        </Section>
        <Section title="Agents" span="half">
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
}: {
  title: string
  span?: keyof typeof SPAN
  /** At the right of the heading. */
  controls?: ReactNode
  children: ReactNode
}) {
  return (
    <section className={cn("flex min-w-0 flex-col gap-2", SPAN[span])}>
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
  // One config, so no keys: hiding its only series would leave an empty chart.
  const { range, chart } = useLineChart({ points, series: own, ...batches })
  return (
    <Section
      title="Pass rate by batch"
      span="full"
      controls={
        <div className="flex flex-wrap items-center justify-end gap-3">
          <p className="font-mono text-xs text-muted">
            click a point to open its trials
          </p>
          <TimeRangeControl {...range} />
        </div>
      }
    >
      <div className="h-36">{chart}</div>
    </Section>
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
  return (
    <>
      <SplitBar
        passed={passed}
        undecided={undecided}
        failed={failed}
        range={figures.passRate ?? undefined}
        isLabelled
      />
      <p className="font-mono text-xs">
        {passed} passed, {undecided} undecided, {failed} failed
      </p>
      {(errored > 0 || ungraded > 0) && (
        <p className="font-mono text-xs text-muted">
          {[
            errored > 0 && gradingErrors(errored),
            ungraded > 0 && withoutGrade(ungraded),
          ]
            .filter(Boolean)
            .join(", ")}
        </p>
      )}
    </>
  )
}

function LastBatchComparison({ lastBatch }: { lastBatch: LastBatch }) {
  const { rate, previousRate, batch, previous } = lastBatch
  const { rateWarning, changeWarning } = lastBatch
  return (
    <>
      <dl className="flex flex-col gap-2">
        <BatchRow term="Last" batch={batch} rate={rate}>
          {rateWarning && <TrustMark {...rateWarning} label="last batch" />}
          <span className="ml-auto flex items-center gap-1">
            <ChangeArrow rate={rate} previousRate={previousRate} />
            {changeWarning && <TrustMark {...changeWarning} label="change" />}
          </span>
        </BatchRow>
        <BatchRow term="Before" batch={previous} rate={previousRate} />
      </dl>
    </>
  )
}

function BatchRow({
  term,
  batch,
  rate,
  children,
}: {
  term: string
  batch: Batch
  rate: number
  children?: ReactNode
}) {
  return (
    <div>
      <dt className="float-left mr-3 text-muted">{term}</dt>
      <dd>
        <span className="flex min-h-6 items-center gap-1 font-mono">
          {formatPercent(rate)}
          {children}
        </span>
        <span className="block font-mono text-xs text-muted">
          {formatDayTime(batch.startedAt)}, {batchLabel(batch.id)}
        </span>
      </dd>
    </div>
  )
}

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
  // One config's trials give each row one cell.
  const { rows } = useMemo(() => failuresGrid(own), [own])
  const drawnRows = rows.map((row) => ({
    ...row,
    cells: row.cells.map((cell) => {
      const { drawn, notDrawn } = newestMarks(cell.trials)
      return { ...cell, all: cell.trials, trials: drawn, notDrawn }
    }),
  }))
  // One tab stop for all the marks, as in the Failures grid: 100 tasks of 5 repeats would
  // otherwise put 500 stops before the dialog's links.
  const { tabIndexOf, navigationProps } = useMarkNavigation(
    drawnRows.flatMap(({ cells }) =>
      cells.flatMap((cell) => cell.trials.map(({ trial_id }) => trial_id))
    ),
    (id, key) => nextMark(drawnRows, id, key)?.trial_id ?? null
  )
  return (
    <ul className="flex flex-col gap-1" {...navigationProps}>
      {drawnRows.map(({ task, cells: [cell] }) => {
        const { config, all: trials, trials: drawn, notDrawn, passed } = cell
        const graded = trials.filter(isGraded).length
        return (
          <li key={task} className="flex items-center gap-3">
            <span title={task} className="min-w-0 flex-1 truncate font-mono">
              {task}
            </span>
            <NotDrawnCount count={notDrawn} />
            <span className="flex flex-wrap justify-end gap-[5px]">
              {drawn.map((trial, index) => (
                <span
                  key={trial.trial_id}
                  data-mark-id={trial.trial_id}
                  className="flex"
                >
                  <VerdictMark
                    verdict={trial.verdict}
                    subject={`${task}, repeat ${notDrawn + index + 1}`}
                    tabIndex={tabIndexOf(trial.trial_id)}
                    onClick={() =>
                      navigate(trialPath(task, config, trial.trial_id))
                    }
                  />
                </span>
              ))}
            </span>
            <span
              title={`${passed} of ${trials.length} passed, ${graded} graded`}
              className="w-12 text-right font-mono text-xs text-muted"
            >
              {passed}/{trials.length}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

function Agents({ own, summary }: { own: TrialListItem[]; summary: Summary }) {
  return (
    <ul className="flex flex-col gap-2">
      {distinctAgents(own, summary).map((agent) => (
        <li key={agent.agentId} className="flex items-center gap-3">
          <AgentAvatar agentId={agent.agentId} size={32} />
          <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3">
            {agent.program ? (
              <ProgramName program={agent.program} />
            ) : (
              "program not recorded"
            )}
            <span className="text-xs text-muted">{agent.version}</span>
            {agent.model ? <ModelName model={agent.model} /> : "no model"}
          </span>
          <span className="font-mono text-xs text-muted">
            {agent.trials} {agent.trials === 1 ? "trial" : "trials"}
          </span>
        </li>
      ))}
    </ul>
  )
}
