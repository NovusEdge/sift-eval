import type { ReactNode } from "react"

import { BatchRename } from "@/components/sift/BatchRename"
import { CheckIcon } from "@/components/sift/CheckIcon"
import { formatDayTime } from "@/components/sift/format"
import { ModelName, ProgramName } from "@/components/sift/ModelName"
import { VerdictMark } from "@/components/sift/VerdictMark"
import type {
  CheckResult,
  GradeRecord,
  RunRecord,
  TrialDetail,
} from "@/lib/api"
import { groupByBatch, UNTRACKED } from "@/lib/data/batches"
import { cn } from "@/lib/utils"
import { OverlayCallList } from "@/screens/failures/OverlayCallList"
import { overlayCalls } from "@/screens/failures/overlayCalls"
import {
  gradeWarnings,
  recordWarnings,
  type VerdictReason,
  verdictReason,
} from "@/screens/failures/trialRecord"
import { formatDuration, VERDICT_TEXT } from "@/screens/failures/trialText"
import { Warning } from "@/screens/failures/Warning"
import { useEvalData } from "@/shell/evalData"

import { loadedOf } from "./agentLoaded"
import { AgentLoaded } from "./AgentLoaded"
import { CheckLine } from "./CheckFacts"
import { checkFacts } from "./gradedVerdict"
import { RunCost } from "./RunCost"
import { VerdictProof } from "./VerdictProof"

/** What decided the trial, how each check came out, and what ran. */
export function TrialRail({ detail }: { detail: TrialDetail }) {
  const { run, grade } = detail
  const verdict = grade?.verdict ?? "ungraded"
  const reason = verdictReason(detail)
  const warnings = [
    ...recordWarnings(detail),
    ...gradeWarnings(detail),
    ...(run.warnings ?? []),
  ]
  return (
    <>
      <div className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-3">
        <span aria-hidden className="flex">
          <VerdictMark verdict={verdict} />
        </span>
        <h2 className="text-2xl font-medium first-letter:uppercase">
          {VERDICT_TEXT[verdict]}
        </h2>
        <VerdictProof detail={detail} className="col-start-2" />
      </div>
      {reason && <Reason reason={reason} checks={grade?.checks ?? []} />}
      {warnings.length > 0 && (
        <ul className="flex flex-col gap-2 text-xs">
          {warnings.map((warning) => (
            <li key={warning} className="wrap-anywhere">
              <Warning>{warning}</Warning>
            </li>
          ))}
        </ul>
      )}
      {/* Keyed so a step to another trial starts with every row folded. */}
      <Checks key={run.trial_id} grade={grade} reason={reason} />
      <Facts run={run} batchName={detail.batch_name ?? undefined} />
    </>
  )
}

const REASON_TINT: Record<string, string> = {
  fail: "border-fail/60 bg-fail/10",
  uncertain: "border-undecided/60 bg-undecided/10",
}

function Reason({
  reason: { verdict, title, isCheck, aside, note, failedChecks },
  checks,
}: {
  reason: VerdictReason
  checks: CheckResult[]
}) {
  // The deciding check's tool calls into the hidden tests, listed in place of its note.
  const calls = isCheck
    ? overlayCalls(checks.find(({ name }) => name === title)?.details)
    : null
  return (
    <section
      aria-label="What decided the verdict"
      className={cn(
        "flex flex-col gap-2 rounded-xl border px-4 py-3",
        REASON_TINT[verdict] ?? "border-line"
      )}
    >
      <h3 className="flex items-center gap-2.5 text-base">
        <span aria-hidden className="flex">
          <VerdictMark verdict={verdict} size={10} />
        </span>
        <span className={cn("min-w-0 wrap-anywhere", isCheck && "font-mono")}>
          {title}
        </span>
        {aside && (
          <span className="shrink-0 font-mono text-xs text-muted">{aside}</span>
        )}
      </h3>
      {calls ? (
        <OverlayCallList calls={calls} />
      ) : (
        note && <p className="wrap-anywhere whitespace-pre-wrap">{note}</p>
      )}
      {failedChecks.length > 0 && (
        <p className="text-muted">
          Also failed:{" "}
          <span className="font-mono wrap-anywhere text-text">
            {failedChecks.join(", ")}
          </span>
        </p>
      )}
    </section>
  )
}

function Checks({
  grade,
  reason,
}: {
  grade: GradeRecord | null
  reason: VerdictReason | null
}) {
  const checks = grade?.checks ?? []
  const hasOpeners = checks.some((check) => checkFacts(grade, check).length > 0)
  if (checks.length === 0) {
    return <p className="font-mono text-muted">no checks ran</p>
  }
  return (
    <ul aria-label="Checks" className="flex flex-col gap-3 font-mono">
      {checks.map((check) => {
        const { name, type, verdict, counted, notes, details } = check
        const wasSkipped = verdict === "skipped"
        const outcome = VERDICT_TEXT[verdict]
        const calls = overlayCalls(details)
        // The reason box already says what the deciding check found.
        const isDecider = reason?.isCheck && reason.title === name
        return (
          <li key={name} className="flex flex-col gap-1">
            <CheckLine
              grade={grade}
              check={check}
              hasOpeners={hasOpeners}
              result={
                counted || wasSkipped ? outcome : `${outcome} · not counted`
              }
            >
              <span
                aria-hidden
                className={cn("flex", !counted && "opacity-50")}
              >
                <VerdictMark
                  verdict={wasSkipped ? "ungraded" : verdict}
                  size={10}
                />
              </span>
              <CheckIcon type={type} className="text-muted" />
              <span
                title={name}
                className={cn(
                  "min-w-0 truncate",
                  !counted && "text-muted",
                  counted && verdict === "fail" && "text-fail"
                )}
              >
                {name}
              </span>
            </CheckLine>
            {!isDecider &&
              (calls ? (
                <OverlayCallList
                  calls={calls}
                  className="pl-[46px] text-xs text-muted"
                />
              ) : (
                notes && (
                  <p className="pl-[46px] font-sans text-xs wrap-anywhere whitespace-pre-wrap text-muted">
                    {notes}
                  </p>
                )
              ))}
          </li>
        )
      })}
    </ul>
  )
}

function Facts({ run, batchName }: { run: RunRecord; batchName?: string }) {
  const model = run.agent?.model || run.model
  const loaded = loadedOf(run)
  const batchStart = useBatchStart(run.batch_id)
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 border-t border-line pt-4">
      <Fact name="Time">{formatDuration(run.duration_ms)}</Fact>
      <Fact name="Cost">
        <RunCost usage={run.usage} />
      </Fact>
      <Fact name="Agent" detail={run.agent_id}>
        <span className="flex flex-wrap items-center gap-2">
          <ProgramName program={run.agent?.program ?? null} model={model} />
          {/* Without a program, "not recorded" already stands for both. */}
          {run.agent?.version ?? (run.agent?.program ? "?" : null)}
        </span>
        <span className="block text-xs text-muted">
          {run.agent?.settings
            ? `${run.agent.settings} settings`
            : "settings ?"}
        </span>
      </Fact>
      <Fact name="Model">{model ? <ModelName model={model} /> : "?"}</Fact>
      {loaded && (
        <Fact name="Loaded">
          {/* Keyed so a step to another trial starts folded. */}
          <AgentLoaded key={run.trial_id} loaded={loaded} />
        </Fact>
      )}
      {run.hidden_tests_in_reach && (
        <Fact name="Hidden tests" detail="the agent ran without a sandbox">
          could be opened
        </Fact>
      )}
      <Fact name="Experiment">{run.experiment ?? UNTRACKED}</Fact>
      <BatchFact
        batchId={run.batch_id}
        name={batchName}
        startedAt={batchStart}
      />
    </dl>
  )
}

function BatchFact({
  batchId,
  name,
  startedAt,
}: {
  batchId: string | null
  name?: string
  startedAt?: string
}) {
  if (batchId === null) return <Fact name="Batch">{UNTRACKED}</Fact>
  const time = startedAt && formatDayTime(startedAt)
  return (
    <>
      <dt className="text-muted">Batch</dt>
      <dd className="min-w-0 font-mono wrap-anywhere">
        <BatchRename key={batchId} batchId={batchId} name={name}>
          {name ? (
            <span title={name} className="truncate">
              {name}
            </span>
          ) : (
            <span>{time ?? batchId}</span>
          )}
        </BatchRename>
        {name && time && (
          <span className="block text-xs text-muted">{time}</span>
        )}
        {/* The id in full, as `sift report --batch` takes it. */}
        {(name || time) && (
          <span className="block text-xs text-muted">{batchId}</span>
        )}
      </dd>
    </>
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
      <dd className="font-mono wrap-anywhere">
        {children}
        {detail && <span className="block text-xs text-muted">{detail}</span>}
      </dd>
    </>
  )
}
