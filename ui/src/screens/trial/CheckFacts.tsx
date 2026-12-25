import { Collapsible } from "@base-ui/react/collapsible"
import { BadgeCheck, ChevronRight } from "lucide-react"
import type { ReactNode } from "react"

import type { CheckResult, GradeRecord } from "@/lib/api"

import { checkFacts, isChecked, outcomeOf, proofTitle } from "./gradedVerdict"

/**
 * A check's line, which opens on what the grade holds about it. `hasOpeners` keeps the right
 * edge of a line with nothing to open level with the lines that have a chevron.
 */
export function CheckLine({
  grade,
  check,
  hasOpeners,
  result,
  children,
}: {
  grade: GradeRecord | null
  check: CheckResult
  hasOpeners: boolean
  /** The check's verdict in words, at the right. */
  result: string
  /** The mark, icon and name. */
  children: ReactNode
}) {
  const facts = checkFacts(grade, check)
  const end = (
    <span className="ml-auto flex items-center gap-2 text-xs whitespace-nowrap text-muted">
      {isChecked(check, outcomeOf(grade, check)) && (
        <span
          title={proofTitle("checked")}
          className="flex items-center gap-1 text-text"
        >
          <BadgeCheck aria-hidden className="size-3.5" />
          checked
        </span>
      )}
      {result}
    </span>
  )
  if (facts.length === 0) {
    return (
      <div className="flex items-center gap-2.5">
        {children}
        {end}
        {hasOpeners && <span aria-hidden className="-ml-1 size-3.5 shrink-0" />}
      </div>
    )
  }
  return (
    <Collapsible.Root>
      <Collapsible.Trigger className="group flex w-full cursor-pointer items-center gap-2.5 rounded-sm text-left outline-ring focus-visible:outline-2">
        {children}
        {end}
        <ChevronRight
          aria-hidden
          className="-ml-1 size-3.5 shrink-0 text-muted group-data-panel-open:rotate-90"
        />
      </Collapsible.Trigger>
      <Collapsible.Panel>
        <dl className="mt-1 ml-[44px] grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-0.5 border-l-2 border-line pl-3 text-xs">
          {facts.map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="text-muted">{name}</dt>
              <dd
                title={name === "proof" ? proofTitle(value) : undefined}
                className="wrap-anywhere"
              >
                {value}
              </dd>
            </div>
          ))}
        </dl>
      </Collapsible.Panel>
    </Collapsible.Root>
  )
}
