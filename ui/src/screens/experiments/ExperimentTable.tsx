import { ChangeArrow } from "@/components/sift/ChangeArrow"
import {
  batchLabel,
  formatDayTime,
  shortBatchId,
} from "@/components/sift/format"
import { LinkRow } from "@/components/sift/LinkRow"
import { Pager } from "@/components/sift/Pager"
import { usePaged } from "@/components/sift/paging"
import { PassRate } from "@/components/sift/PassRate"
import { SplitBar } from "@/components/sift/SplitBar"
import { TrustMark } from "@/components/sift/TrustMark"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { BatchProgress } from "@/lib/api"
import { UNTRACKED } from "@/lib/data/batches"
import { groupBy } from "@/lib/data/groupBy"
import { Link } from "@/lib/route"
import { cn } from "@/lib/utils"
import { BatchMoon } from "@/shell/RunBar"
import { useRuns } from "@/shell/runs"

import type { BatchRow, ExperimentGroup } from "./experimentGroups"

const HEAD = "h-10 text-xs font-normal text-muted"

/**
 * One table for every experiment, so that their columns line up. It is in pages of batch rows,
 * and an experiment split across two has its heading on both.
 */
export function ExperimentTable({ groups }: { groups: ExperimentGroup[] }) {
  const paged = usePaged(
    groups.flatMap((group) => group.batches.map((batch) => ({ group, batch }))),
    "experiments"
  )
  const onPage = [...groupBy(paged.rows, ({ group }) => group.name)]

  return (
    <div className="overflow-clip rounded-xl border border-line bg-surface">
      <Table className="font-mono [&_td:first-child]:pl-6 [&_td:last-child]:pr-6 [&_th:first-child]:pl-6 [&_th:last-child]:pr-6">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className={HEAD} title="When its first trial started">
              when (UTC)
            </TableHead>
            <TableHead className={HEAD}>batch</TableHead>
            <TableHead className={cn(HEAD, "text-right")}>trials</TableHead>
            <TableHead className={cn(HEAD, "pl-8")}>pass rate</TableHead>
            <TableHead
              className={HEAD}
              title="Against the previous graded batch of the same configs"
            >
              vs previous
            </TableHead>
            {/* Wraps: on one line these three words set the table's least width. */}
            <TableHead className={cn(HEAD, "w-2/5 py-1 whitespace-normal")}>
              {/* In the order and colours of a row's three bars. */}
              <span className="text-pass">passed</span>
              {" · "}
              <span className="text-undecided">undecided</span>
              {" · "}
              <span className="text-fail">failed</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        {onPage.map(([name, rows]) => (
          <TableBody
            key={name}
            className="border-b border-line last:border-b-0"
          >
            {/* Counts the whole experiment, not the part on this page. */}
            <ExperimentHeading group={rows[0].group} />
            {rows.map(({ batch }) => (
              <Row key={batch.id} batch={batch} />
            ))}
          </TableBody>
        ))}
      </Table>
      <Pager
        paged={paged}
        unit="batches"
        className="border-t border-line px-6 py-3"
      />
    </div>
  )
}

function ExperimentHeading({
  group: { name, batches },
}: {
  group: ExperimentGroup
}) {
  const trials = batches.reduce((sum, batch) => sum + batch.trials, 0)
  const size = [
    counted(batches.length, "batch", "batches"),
    counted(trials, "trial", "trials"),
  ]
  return (
    <TableRow className="hover:bg-transparent">
      <TableHead scope="rowgroup" colSpan={6} className="h-14 font-normal">
        <span className="flex items-baseline justify-between gap-4">
          <span className={cn("text-base", name === UNTRACKED && "text-muted")}>
            {name}
          </span>
          <span className="text-xs text-muted">{size.join(" · ")}</span>
        </span>
      </TableHead>
    </TableRow>
  )
}

const counted = (count: number, one: string, many: string) =>
  `${count} ${count === 1 ? one : many}`

function Row({ batch }: { batch: BatchRow }) {
  const run = useRuns().batches.find(
    ({ batch_id, state }) => batch_id === batch.id && state === "running"
  )
  if (batch.id === UNTRACKED) {
    // The server has no batch filter that finds these trials, so the row opens nothing.
    return (
      <TableRow className="h-11 hover:bg-transparent">
        <TableCell
          title="Trials recorded without a batch, from any number of runs"
          className="text-muted"
        >
          –
        </TableCell>
        <TableCell className="text-muted">{UNTRACKED}</TableCell>
        <Figures batch={batch} />
      </TableRow>
    )
  }

  const when = formatDayTime(batch.startedAt, { hasZone: false })
  const destination = { to: "/failures", filters: { batch: batch.id } }
  return (
    <LinkRow {...destination} className="h-11">
      <TableCell>
        <Link
          {...destination}
          aria-label={`${when} UTC, ${batchLabel(batch.id, batch.name)}: open in Failures`}
          title={batch.name}
          className={cn(
            "rounded-sm outline-ring focus-visible:outline-2 focus-visible:outline-offset-4",
            batch.name && "block max-w-56 truncate"
          )}
        >
          {batch.name ?? when}
        </Link>
        {batch.name && <span className="text-xs text-muted">{when}</span>}
      </TableCell>
      <TableCell title={batch.id}>{shortBatchId(batch.id)}</TableCell>
      <Figures batch={batch} run={run} />
    </LinkRow>
  )
}

function Figures({ batch, run }: { batch: BatchRow; run?: BatchProgress }) {
  const { passed, undecided, failed } = batch
  return (
    <>
      {run ? <RunningFigures run={run} /> : <SettledFigures batch={batch} />}
      <TableCell className="min-w-24">
        <SplitBar
          passed={passed}
          undecided={undecided}
          failed={failed}
          range={run ? undefined : (batch.passRate ?? undefined)}
        />
      </TableCell>
    </>
  )
}

/** No pass rate or change: part of a batch compares badly with a whole one. */
function RunningFigures({ run }: { run: BatchProgress }) {
  const why = `still running: ${run.finished} of ${run.planned} trials`
  return (
    <>
      {/* Unspaced, and the moon a column on: the row is then no wider than a finished one. */}
      <TableCell title={why} className="text-right text-xs">
        {run.finished}/{run.planned}
      </TableCell>
      <TableCell title={why} className="pl-8">
        <BatchMoon state="running" />
        <span className="sr-only">{why}</span>
      </TableCell>
      <TableCell title={why}>
        <span className="sr-only">{why}</span>
      </TableCell>
    </>
  )
}

function SettledFigures({ batch }: { batch: BatchRow }) {
  const { passRate, previousRate, passed, undecided, failed } = batch
  return (
    <>
      <TableCell className="text-right">{batch.trials}</TableCell>
      <TableCell className="pl-8">
        <span className="flex items-center gap-1">
          <PassRate
            rate={passRate?.rate ?? null}
            gradedTrials={passed + undecided + failed}
          />
          {batch.rateWarning && (
            <TrustMark {...batch.rateWarning} label="pass rate" />
          )}
        </span>
      </TableCell>
      <TableCell>
        <span className="flex items-center gap-1">
          {passRate && (
            <ChangeArrow rate={passRate.rate} previousRate={previousRate} />
          )}
          {batch.changeWarning && (
            <TrustMark {...batch.changeWarning} label="change" />
          )}
        </span>
      </TableCell>
    </>
  )
}
