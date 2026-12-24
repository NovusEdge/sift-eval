import type { ReactNode } from "react"

import { formatDayTime } from "@/components/sift/format"
import { ModelName, ProgramName } from "@/components/sift/ModelName"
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
import { OverlayCallList } from "./OverlayCallList"
import { type OverlayCall, overlayCalls } from "./overlayCalls"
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
  const reason = verdictReason(detail)
  const warnings = [...recordWarnings(detail), ...gradeWarnings(detail)]
  const prompt = run.task_snapshot.prompt ?? ""

  return (
    <div className="flex flex-col gap-4 text-sm">
      <Outcome detail={detail} />
      {reason && (
        <Reason
          reason={reason}
          calls={
            reason.isCheck
              ? overlayCalls(
                  grade?.checks.find(({ name }) => name === reason.title)
                    ?.details
                )
              : null
          }
        />
      )}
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
              <span aria-hidden>?</span>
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
  calls,
}: {
  reason: VerdictReason
  /** The deciding check's tool calls into the hidden tests, listed in place of its note. */
  calls: OverlayCall[] | null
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
      {calls ? (
        <OverlayCallList calls={calls} />
      ) : (
        note && <p className="break-words whitespace-pre-wrap">{note}</p>
      )}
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
  const model = run.agent?.model || run.model
  const batchStart = useBatchStart(run.batch_id)
  return (
    <dl
      data-block="trial.meta"
      className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2"
    >
      <Fact name="Agent" detail={run.agent_id}>
        <span className="flex items-center gap-2">
          <ProgramName program={run.agent?.program ?? null} model={model} />
          {run.agent?.version}
        </span>
      </Fact>
      {model && (
        <Fact name="Model">
          <ModelName model={model} />
        </Fact>
      )}
      <Fact name="Experiment">{run.experiment ?? UNTRACKED}</Fact>
      <Fact name="Batch" detail={batchStart && formatDayTime(batchStart)}>
        {/* In full, as `sift report --batch` takes it. */}
        {run.batch_id ?? UNTRACKED}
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
