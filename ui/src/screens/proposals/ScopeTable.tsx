import type { ReactNode } from "react"

import type { RegradeScope } from "@/lib/api"
import { printableCode } from "@/lib/data/undecided"

/** What grading would run and call. A command is shown whole: the person allows it to run. */
export function ScopeTable({
  trialsLabel,
  trials,
  scope,
  startedBy,
}: {
  trialsLabel: string
  trials: ReactNode
  scope: RegradeScope
  startedBy: string
}) {
  return (
    <dl className="divide-y divide-line rounded-xl border border-line text-sm">
      <Row label={trialsLabel}>{trials}</Row>
      <Row label="Commands run for each">
        {scope.commands.length === 0 && "none"}
        <ul className="flex flex-col gap-1.5">
          {scope.commands.map(({ check, command }) => (
            <Named key={check} name={check}>
              {printableCode(command)}
            </Named>
          ))}
        </ul>
      </Row>
      <Row label="Models called">
        {scope.judge_checks.length === 0 && "none"}
        <ul className="flex flex-col gap-1.5">
          {scope.judge_checks.map(({ check, provider, model, endpoint }) => (
            <Named key={check} name={check}>
              {printableCode(
                `${provider} ${model}${endpoint ? ` at ${endpoint}` : ""}`
              )}
            </Named>
          ))}
        </ul>
      </Row>
      <Row label="Started by">{startedBy}</Row>
    </dl>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-x-4 gap-y-1 px-3.5 py-2.5 sm:grid-cols-[160px_minmax(0,1fr)]">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 wrap-anywhere">{children}</dd>
    </div>
  )
}

function Named({ name, children }: { name: string; children: ReactNode }) {
  return (
    <li className="grid grid-cols-[96px_minmax(0,1fr)] gap-3">
      <span className="wrap-anywhere">{printableCode(name)}</span>
      {/* A command can hold a whole script. A line cut in half at the bottom shows there is more. */}
      <code className="max-h-47.5 overflow-y-auto font-mono text-xs leading-5 wrap-anywhere whitespace-pre-wrap text-muted">
        {children}
      </code>
    </li>
  )
}
