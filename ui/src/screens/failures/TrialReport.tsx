import type { ReactNode } from "react"

import { formatDay } from "@/components/sift/format"
import { VerdictMark } from "@/components/sift/VerdictMark"
import type { RunRecord, TrialDetail } from "@/lib/api"
import { groupByBatch, UNTRACKED } from "@/lib/data/batches"
import { formatCost } from "@/lib/data/cost"
import { useSettings } from "@/lib/settings"
import { cn } from "@/lib/utils"
import { useEvalData } from "@/shell/evalData"

import { ChecksFold } from "./ChecksFold"
import { DiffFold } from "./DiffFold"
import { Fold } from "./Fold"
import { OutputFold } from "./OutputFold"
import { StepsFold } from "./StepsFold"
import {
  diffState,
  gradeWarnings,
  recordWarnings,
  type VerdictReason,
  verdictReason,
} from "./trialRecord"
import { formatDuration, VERDICT_TEXT } from "./trialText"
import { Warning } from "./Warning"

/** Everything the panel says about one trial, below its header. */
export function TrialReport({ detail }: { detail: TrialDetail }) {
  const { run, grade, diff, trace, output, stderr } = detail
  const { data: summary } = useEvalData().summary
  const reason = verdictReason(detail)
  const warnings = [
    ...recordWarnings(detail),
    ...(summary ? gradeWarnings(run.trial_id, summary) : []),
  ]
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
        <OutputFold output={output} stderr={stderr} />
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

function Reason({
  reason: { verdict, title, isCheck, aside, note, failedChecks },
}: {
  reason: VerdictReason
}) {
  return (
    <section
      aria-label="What decided the verdict"
      className="flex flex-col gap-2 rounded-sm border border-line px-5 py-4"
    >
      <h3 className="flex items-center gap-2.5 text-base">
        <span aria-hidden className="flex">
          <VerdictMark verdict={verdict} size={10} />
        </span>
        <span className={cn("min-w-0 break-words", isCheck && "font-mono")}>
          {title}
        </span>
        {aside && (
          <span className="shrink-0 font-mono text-xs text-muted">{aside}</span>
        )}
      </h3>
      {note && <p className="break-words whitespace-pre-wrap">{note}</p>}
      {failedChecks.length > 0 && (
        <p className="text-muted">
          Also failed:{" "}
          <span className="font-mono break-words text-text">
            {failedChecks.join(", ")}
          </span>
        </p>
      )}
    </section>
  )
}

/** Which agent, model, experiment and batch the trial belongs to. */
function Origin({ run }: { run: RunRecord }) {
  const program = [run.agent?.program, run.agent?.version]
    .filter(Boolean)
    .join(" ")
  const model = run.agent?.model || run.model
  // Not `batchLabel`: its text starts with "batch", which the row's own label already says.
  const batch = run.batch_id?.split("-").at(-1) ?? UNTRACKED
  const batchStart = useBatchStart(run.batch_id)
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2">
      <Fact name="Agent" detail={run.agent_id}>
        {program || "not recorded"}
      </Fact>
      {model && <Fact name="Model">{model}</Fact>}
      <Fact name="Experiment">{run.experiment ?? UNTRACKED}</Fact>
      <Fact
        name="Batch"
        detail={
          batchStart &&
          `${formatDay(batchStart)}, ${batchStart.slice("YYYY-MM-DDT".length, "YYYY-MM-DDTHH:MM".length)} UTC`
        }
      >
        <span title={run.batch_id ?? undefined}>{batch}</span>
      </Fact>
    </dl>
  )
}

/** Undefined for untracked trials, which belong to no one run, and until the trials load. */
function useBatchStart(batchId: string | null): string | undefined {
  const { data: trials } = useEvalData().trials
  return groupByBatch(trials ?? []).find(({ id }) => id === batchId)?.startedAt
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
