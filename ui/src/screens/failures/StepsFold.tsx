import { useMemo } from "react"

import type { TraceEvent } from "@/lib/api"
import { pairSteps, type Step, type StepKind } from "@/lib/data/steps"
import { cn } from "@/lib/utils"

import { Fold } from "./Fold"
import { callText } from "./trialText"
import { Warning } from "./Warning"

type StepLook = StepKind | "failedCommand"

/**
 * In the order of the legend. Each kind has its own height, and a failed command is a hollow
 * command, so none rests on colour alone.
 */
const LOOKS: Record<StepLook, { label: string; bar: string }> = {
  read: { label: "read", bar: "h-2.5 bg-muted-foreground" },
  edit: { label: "edit", bar: "h-3.5 bg-primary" },
  command: { label: "command", bar: "h-5 bg-text" },
  failedCommand: { label: "command failed", bar: "h-5 border border-text" },
  other: { label: "other", bar: "h-1.5 border border-muted-foreground" },
}

function lookOf({ kind, failed }: Step): StepLook {
  return kind === "command" && failed ? "failedCommand" : kind
}

export function StepsFold({ trace }: { trace: TraceEvent[] }) {
  const steps = useMemo(() => pairSteps(trace), [trace])
  const isMissing = trace.length === 0
  return (
    <Fold
      title="Steps"
      summary={isMissing ? <Warning>not recorded</Warning> : steps.length}
      preview={steps.length > 0 && <StepStrip steps={steps} />}
    >
      {steps.length > 0 ? <StepList steps={steps} /> : null}
    </Fold>
  )
}

function StepStrip({ steps }: { steps: Step[] }) {
  const looks = (Object.keys(LOOKS) as StepLook[])
    .map((look) => ({
      look,
      count: steps.filter((step) => lookOf(step) === look).length,
    }))
    .filter(({ count }) => count > 0)
  const counts = looks.map(({ look, count }) => `${count} ${LOOKS[look].label}`)
  return (
    <div data-block="trial.steps-strip" className="flex flex-col gap-3">
      <div
        role="img"
        aria-label={`${steps.length} steps: ${counts.join(", ")}`}
        className="flex flex-wrap items-end gap-1"
      >
        {steps.map((step, index) => (
          <span
            key={index}
            title={`${index + 1}. ${LOOKS[lookOf(step)].label}: ${step.call.name} ${callText(step.call)}`}
            className="flex h-5 items-end"
          >
            <StepBar look={lookOf(step)} />
          </span>
        ))}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-muted">
        {looks.map(({ look }) => (
          <li key={look} className="flex items-end gap-1.5">
            <StepBar look={look} />
            {LOOKS[look].label}
          </li>
        ))}
      </ul>
    </div>
  )
}

function StepBar({ look }: { look: StepLook }) {
  return <span className={cn("w-2 rounded-[1px]", LOOKS[look].bar)} />
}

function StepList({ steps }: { steps: Step[] }) {
  return (
    <ol className="flex flex-col gap-2 font-mono text-xs">
      {steps.map((step, index) => {
        const { call, result, failed } = step
        const text = callText(call)
        return (
          <li key={index} className="flex items-center gap-3">
            <span className="flex h-5 w-2 shrink-0 items-center">
              <StepBar look={lookOf(step)} />
            </span>
            <span className="shrink-0">{call.name}</span>
            <span title={text} className="min-w-0 truncate text-muted">
              {text}
            </span>
            {failed && <span className="ml-auto pl-3">failed</span>}
            {!result && (
              <span className="ml-auto pl-3 whitespace-nowrap">no answer</span>
            )}
          </li>
        )
      })}
    </ol>
  )
}
