import { Sparkline } from "@/components/dither-kit/sparkline"
import { CopyText } from "@/components/sift/CopyText"
import { formatDayTime, formatPercent } from "@/components/sift/format"
import { ModelName } from "@/components/sift/ModelName"
import { Tile } from "@/components/sift/Tile"
import { TrustMark } from "@/components/sift/TrustMark"
import { VerdictMark } from "@/components/sift/VerdictMark"
import type { EvalEntry } from "@/lib/api"
import { evalTitle } from "@/lib/data/evalList"
import { firstRunCommands, pathEnd } from "@/lib/data/newEval"
import { runningCount } from "@/lib/data/runProgress"
import { evalPath, Link } from "@/lib/route"
import { EvalMoon } from "@/shell/EvalMoon"
import { useBatchProgress } from "@/shell/runs"

/** One eval on the home. The whole card is one link to its Overview. */
export function EvalCard({ entry }: { entry: EvalEntry }) {
  const title = evalTitle(entry)
  const lastRun = entry.last_run_at
    ? formatDayTime(entry.last_run_at)
    : entry.error
      ? "?"
      : "never run"
  return (
    <Tile
      title={title}
      titleMark={
        <span className="flex items-center gap-3">
          <EvalMoon />
          <span className="truncate">{title}</span>
        </span>
      }
      isName
      actions={<span className="font-mono text-xs text-muted">{lastRun}</span>}
      className="relative h-72 outline-offset-2 outline-ring has-[a:focus-visible]:outline-2 [&_button]:relative [&_button]:z-10"
    >
      {entry.name !== null && !entry.error && (
        <Link
          to={evalPath(entry.name)}
          leavesEval
          aria-label={`Open ${title}`}
          className="absolute inset-0 rounded-sm outline-none"
        />
      )}
      <div className="flex h-full flex-col font-mono text-xs">
        <p className="-mt-2 mb-3 h-4 truncate pl-10 text-muted">
          {entry.project}
        </p>
        <CardBody entry={entry} />
      </div>
    </Tile>
  )
}

const EMPTY =
  "flex min-h-0 flex-1 flex-col justify-center-safe gap-3 rounded-sm border border-dashed border-line px-4 py-3"

function CardBody({ entry }: { entry: EvalEntry }) {
  // ponytail: one progress request per eval listed. With many evals, put the count on the
  // eval list route instead.
  const batches = useBatchProgress(entry.error ? null : entry.name)
  const running = runningCount(batches)
  if (entry.error) {
    return (
      <div className={`${EMPTY} overflow-y-auto`}>
        <p className="font-sans text-sm text-fail">Could not load this eval</p>
        <p className="leading-5 break-words text-muted">{entry.error}</p>
      </div>
    )
  }
  return (
    <>
      <Lead entry={entry} />
      <p className="mt-4 text-muted">
        <Count
          value={entry.pass_rates ? Object.keys(entry.pass_rates).length : null}
          noun="config"
        />
        <span className="px-2">·</span>
        <Count value={entry.task_count} noun="task" />
        <span className="px-2">·</span>
        <Count value={entry.trial_count} noun="trial" />
      </p>
      <p className="mt-3 flex h-4 items-center justify-between gap-3">
        {running ? (
          <Running {...running} />
        ) : (
          entry.lead && <Failures entry={entry} />
        )}
        <WaitingProposals entry={entry} />
      </p>
    </>
  )
}

function Running({ finished, planned }: { finished: number; planned: number }) {
  return (
    <span
      className="flex items-center gap-2"
      title={`Running: ${finished} of ${planned} trials finished`}
    >
      <EvalMoon size={16} isWorking />
      <span className="sr-only">Running, trials finished:</span>
      {finished} / {planned}
    </span>
  )
}

function WaitingProposals({
  entry: { name, open_proposals: waiting },
}: {
  entry: EvalEntry
}) {
  if (name === null || !waiting) return null
  return (
    // Above the card's own link, which covers it.
    <Link
      to={evalPath(name, "/eval/proposals")}
      leavesEval
      className="relative z-10 ml-auto shrink-0 rounded-sm text-undecided underline outline-ring focus-visible:outline-2"
    >
      {waiting} {waiting === 1 ? "proposal waits" : "proposals wait"}
    </Link>
  )
}

function Lead({ entry }: { entry: EvalEntry }) {
  const { lead } = entry
  if (!lead) {
    return (
      <div className={EMPTY}>
        {entry.trial_count ? (
          <p className="font-sans text-sm">Nothing graded</p>
        ) : (
          <>
            <p className="font-sans text-sm font-medium">Next: write tasks</p>
            <p className="text-muted">Give this to your agent</p>
            <CopyText
              text={firstRunCommands(entry).guide}
              shown={entry.guide_path ? pathEnd(entry.guide_path) : undefined}
            />
          </>
        )}
      </div>
    )
  }
  return (
    <div className="flex-1">
      <p className="mb-3 flex items-center gap-3 text-sm">
        {lead.model && <ModelName model={lead.model} />}
        <span className="truncate text-muted">{lead.config}</span>
      </p>
      <div className="flex items-end gap-4">
        <p
          className="flex items-baseline gap-2"
          title={`pass rate over ${lead.graded} graded trials`}
        >
          <span className="text-[64px] leading-12 font-bold tracking-tight">
            {formatPercent(lead.pass_rate).replace("%", "")}
          </span>
          <span className="text-2xl leading-12 font-light text-muted">%</span>
        </p>
        {lead.stale_trials > 0 && (
          <TrustMark
            reasons={[{ reason: "stale", count: lead.stale_trials }]}
            label="pass rate"
          />
        )}
        <div className="ml-auto h-14 w-36">
          <Sparkline
            data={lead.batch_pass_rates}
            color="accent"
            // A pass rate's whole scale, so that two cards compare.
            yMax={1}
            className="h-full w-full"
          />
        </div>
      </div>
    </div>
  )
}

function Count({ value, noun }: { value: number | null; noun: string }) {
  return (
    <span>
      <span className="text-text">{value ?? "?"}</span> {noun}
      {value === 1 ? "" : "s"}
    </span>
  )
}

function Failures({ entry }: { entry: EvalEntry }) {
  const everyTime = entry.tasks_failing_every_time ?? 0
  const worst = entry.worst_task
  if (everyTime === 0 && !worst) {
    return (
      <span className="flex items-center gap-2 text-muted">
        <VerdictMark verdict="pass" size={10} />
        no task has failed
      </span>
    )
  }
  return (
    <span className="flex min-w-0 items-center gap-2">
      <VerdictMark verdict="fail" size={10} />
      {everyTime > 0 ? (
        <span className="truncate">
          {everyTime} {everyTime === 1 ? "task fails" : "tasks fail"} every time
        </span>
      ) : (
        worst && (
          <span className="truncate">
            {worst.task}{" "}
            <span className="text-muted">
              fails {worst.failed} of {worst.graded}
            </span>
          </span>
        )
      )}
    </span>
  )
}
