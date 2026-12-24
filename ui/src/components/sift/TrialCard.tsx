import { useEffect, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { batchLabel, formatDayTime } from "@/components/sift/format"
import { ModelName, ModelText, ProgramName } from "@/components/sift/ModelName"
import { modelParts, programMark } from "@/components/sift/modelProvider"
import { VERDICT_LABEL, VerdictMark } from "@/components/sift/VerdictMark"
import type { CheckResult, TrialListItem } from "@/lib/api"
import { UNTRACKED } from "@/lib/data/batches"
import { formatCost } from "@/lib/data/cost"
import { useSettings } from "@/lib/settings"
import { cn } from "@/lib/utils"
import { formatDuration, VERDICT_TEXT } from "@/screens/failures/trialText"
import { Warning } from "@/screens/failures/Warning"
import { useEvalData } from "@/shell/evalData"

import { byConcern, heldChecks, loadChecks } from "./trialChecks"

// The list's words for a gap, where the trial panel has its own.
const PANEL_WORDS: Record<string, string> = {
  "run stopped at its timeout": "timed out",
  "diff capture failed": "diff not captured",
}

const MOST_CHECKS = 8

/** Long enough that a pointer on its way across the marks asks for nothing. */
const MS_BEFORE_ASKING = 250

/** The model on the program's line: without its mark where the program's is the same one. */
function CardModel({
  program,
  model,
}: {
  program: string | null
  model: string
}) {
  const { mark } = modelParts(model)
  const isMarked = !!program && programMark(program) === mark
  return isMarked ? <ModelText model={model} /> : <ModelName model={model} />
}

/** What a person wants to know about a trial before opening it. */
export function TrialCard({
  trial,
  repeat,
  isOpen,
}: {
  trial: TrialListItem
  repeat: number
  /** False while the card fades out. */
  isOpen: boolean
}) {
  const { settings } = useSettings()
  const { data: summary } = useEvalData().summary
  const agent = summary?.configs[trial.config_slug]?.agents[trial.agent_id]
  const { status, verdict, cost_usd } = trial

  return (
    <div className="flex flex-col gap-2">
      <p className="flex items-center gap-2 text-sm">
        <span aria-hidden className="flex">
          <VerdictMark verdict={verdict} size={10} />
        </span>
        <span className="font-medium first-letter:uppercase">
          {VERDICT_LABEL[verdict]}
        </span>
        {status !== "ok" && (
          <span className="ml-auto font-mono text-undecided">
            {status.replace("_", " ")}
          </span>
        )}
      </p>
      <div className="flex flex-col gap-0.5 font-mono break-words">
        <p>{trial.task}</p>
        <p className="text-muted">
          {trial.config_slug} · repeat {repeat}
        </p>
        <p className="text-muted">
          {formatDayTime(trial.started_at)} ·{" "}
          {batchLabel(trial.batch_id ?? UNTRACKED)}
        </p>
        <p className="text-muted">
          {formatDuration(trial.duration_ms)} ·{" "}
          {cost_usd === null
            ? "cost not recorded"
            : formatCost(cost_usd, settings.currency)}
        </p>
        {(agent?.program || agent?.model) && (
          <p className="flex flex-wrap items-center gap-x-2 text-muted">
            {agent.program && (
              <ProgramName program={agent.program} model={agent.model} />
            )}
            {agent.model && (
              <CardModel program={agent.program} model={agent.model} />
            )}
          </p>
        )}
      </div>
      {trial.record_gaps.length > 0 && (
        <ul className="flex flex-col gap-1">
          {trial.record_gaps.map((gap) => (
            <li key={gap}>
              <Warning>{PANEL_WORDS[gap] ?? gap}</Warning>
            </li>
          ))}
        </ul>
      )}
      <div className="border-t border-line pt-2">
        <Checks trial={trial} isOpen={isOpen} />
      </div>
    </div>
  )
}

function Checks({ trial, isOpen }: { trial: TrialListItem; isOpen: boolean }) {
  const [checks, setChecks] = useState(() => heldChecks(trial))
  const [hasFailed, setHasFailed] = useState(false)

  useEffect(() => {
    if (!isOpen || checks) return
    let isWanted = true
    const wait = setTimeout(() => {
      loadChecks(trial).then(
        (loaded) => isWanted && setChecks(loaded),
        () => isWanted && setHasFailed(true)
      )
    }, MS_BEFORE_ASKING)
    return () => {
      isWanted = false
      clearTimeout(wait)
    }
  }, [trial, isOpen, checks])

  if (checks) return <CheckLines checks={checks} />
  if (hasFailed) return <p className="text-muted">could not load the checks</p>
  return <Skeleton width="80%" />
}

function CheckLines({ checks }: { checks: CheckResult[] }) {
  if (checks.length === 0) return <p className="text-muted">no checks ran</p>
  const hidden = checks.length - MOST_CHECKS
  return (
    <ul className="flex flex-col gap-1 font-mono">
      {byConcern(checks)
        .slice(0, MOST_CHECKS)
        .map(({ name, verdict, counted, notes }) => (
          <li key={name}>
            <p
              className={cn(
                "flex items-center gap-2",
                !counted && "text-muted"
              )}
            >
              <VerdictMark
                verdict={verdict === "skipped" ? "ungraded" : verdict}
                size={10}
              />
              <span className="min-w-0 truncate">{name}</span>
              {verdict === "skipped" && (
                <span className="ml-auto">{VERDICT_TEXT.skipped}</span>
              )}
            </p>
            {verdict === "fail" && notes && (
              <p className="truncate pl-[18px] font-sans text-muted">
                {notes.trim().split("\n")[0]}
              </p>
            )}
          </li>
        ))}
      {hidden > 0 && <li className="text-muted">+{hidden} more</li>}
    </ul>
  )
}
