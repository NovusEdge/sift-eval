import type { ReactNode } from "react"

import { formatDay } from "@/components/sift/format"
import { VerdictMark } from "@/components/sift/VerdictMark"
import type { GradeVerdict, RunRecord, TrialDetail } from "@/lib/api"
import { UNTRACKED } from "@/lib/data/batches"
import { formatCost } from "@/lib/data/cost"
import { useSettings } from "@/lib/settings"
import { cn } from "@/lib/utils"

import { ChecksFold } from "./ChecksFold"
import { DiffFold } from "./DiffFold"
import { Fold } from "./Fold"
import { StepsFold } from "./StepsFold"
import {
  diffState,
  recordWarnings,
  type VerdictReason,
  verdictReason,
} from "./trialRecord"
import { formatDuration, VERDICT_TEXT } from "./trialText"
import { Warning } from "./Warning"

/** Everything the panel says about one trial, below its header. */
export function TrialReport({ detail }: { detail: TrialDetail }) {
  const { run, grade, diff, trace } = detail
  const reason = verdictReason(detail)
  const warnings = recordWarnings(detail)
  const prompt = run.task_snapshot.prompt ?? ""

  return (
    <div className="flex flex-col gap-4 text-sm">
      <Outcome detail={detail} />
      {reason && <Reason reason={reason} />}
      {warnings.length > 0 && (
        <ul className="flex flex-wrap gap-x-6 gap-y-2">
          {warnings.map((warning) => (
            <li key={warning}>
              <Warning>{warning}</Warning>
            </li>
          ))}
        </ul>
      )}
      <Origin run={run} />
      <div className="mt-2 border-t border-line">
        <ChecksFold checks={grade?.checks ?? []} />
        <DiffFold diff={diff} state={diffState(detail)} />
        <StepsFold trace={trace} />
        <Fold
          title="Prompt"
          summary={
            prompt ? (
              <span aria-hidden className="group-data-panel-open:hidden">
                {prompt}
              </span>
            ) : (
              "not recorded"
            )
          }
        >
          {prompt ? (
            <p className="leading-6 break-words whitespace-pre-wrap">
              {prompt}
            </p>
          ) : null}
        </Fold>
      </div>
    </div>
  )
}

function Outcome({ detail: { run, grade } }: { detail: TrialDetail }) {
  const { settings } = useSettings()
  const verdict = grade?.verdict ?? "ungraded"
  const cost = run.usage?.cost_usd ?? null
  return (
    <div className="flex items-center gap-3">
      <span aria-hidden className="flex">
        <VerdictMark verdict={verdict} />
      </span>
      <h2 className="text-2xl font-medium first-letter:uppercase">
        {VERDICT_TEXT[verdict]}
      </h2>
      <p className="ml-auto font-mono text-muted">
        <span title="duration">{formatDuration(run.duration_ms)}</span>
        {" · "}
        <span title={cost === null ? "cost: not recorded" : "cost"}>
          {cost === null ? (
            <>
              <span aria-hidden>–</span>
              <span className="sr-only">cost not recorded</span>
            </>
          ) : (
            formatCost(cost, settings.currency)
          )}
        </span>
      </p>
    </div>
  )
}

const REASON_EDGE: Record<GradeVerdict, string> = {
  pass: "border-l-line",
  fail: "border-l-fail",
  uncertain: "border-l-undecided",
  error: "border-l-muted-foreground",
}

function Reason({
  reason: { verdict, title, isCheck, isRequired, note },
}: {
  reason: VerdictReason
}) {
  return (
    <section
      aria-label="What decided the verdict"
      className={cn(
        "flex flex-col gap-2 rounded-sm border border-l-2 border-line px-5 py-4",
        REASON_EDGE[verdict]
      )}
    >
      <h3 className={cn("text-base", isCheck && "font-mono")}>
        {title}
        {isRequired && (
          <span className="pl-2.5 text-xs text-muted">required</span>
        )}
      </h3>
      {note && <p className="break-words whitespace-pre-wrap">{note}</p>}
    </section>
  )
}

/** Which agent, experiment and batch the trial belongs to. */
function Origin({ run }: { run: RunRecord }) {
  const program = [run.agent?.program, run.agent?.version]
    .filter(Boolean)
    .join(" ")
  // The first part of a batch id repeats its start time.
  const batch = run.batch_id?.split("-").at(-1) ?? UNTRACKED
  const time = run.started_at.slice(
    "YYYY-MM-DDT".length,
    "YYYY-MM-DDTHH:MM".length
  )
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2">
      <Fact name="Agent" detail={run.agent_id}>
        {program || "not recorded"}
      </Fact>
      <Fact name="Experiment">{run.experiment ?? UNTRACKED}</Fact>
      <Fact name="Batch" detail={`${formatDay(run.started_at)}, ${time} UTC`}>
        <span title={run.batch_id ?? undefined}>{batch}</span>
      </Fact>
    </dl>
  )
}

function Fact({
  name,
  detail,
  children,
}: {
  name: string
  detail?: string
  children: ReactNode
}) {
  return (
    <>
      <dt className="text-muted">{name}</dt>
      <dd className="font-mono break-words">
        {children}
        {detail && <span className="text-muted"> · {detail}</span>}
      </dd>
    </>
  )
}
