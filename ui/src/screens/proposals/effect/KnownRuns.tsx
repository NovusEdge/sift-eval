import { CircleHelp, CircleX, type LucideIcon, UserRoundX } from "lucide-react"
import type { ReactNode } from "react"

import { Tag } from "@/components/sift/Tag"
import type { ProposalRevision } from "@/lib/api"
import { cn } from "@/lib/utils"

import {
  type KnownEffect,
  knownGroups,
  knownRunName,
  notBrokenSentence,
  saidOf,
} from "./knownGroups"
import { counted } from "./outcomes"
import { Section } from "./parts"

/** What the change does to the trials whose right answer is known. */
export function KnownRuns({ revision }: { revision: ProposalRevision }) {
  if (revision.known.length === 0) return null
  const groups = knownGroups(revision.known)
  const { broken, brokenUnconfirmed, notKnown } = groups
  const rest = notBrokenSentence(groups)
  return (
    <Section title="Known runs">
      <div className="flex flex-col gap-4">
        {broken.length > 0 && <BrokenRuns runs={broken} />}
        {brokenUnconfirmed.length > 0 && (
          <RunList
            icon={UserRoundX}
            title={`It would break ${counted(brokenUnconfirmed.length, "run")} whose right answer nobody has confirmed`}
            runs={brokenUnconfirmed}
          />
        )}
        {notKnown.length > 0 && (
          <RunList
            icon={CircleHelp}
            className="border-dashed border-muted"
            title={`Not known for ${counted(notKnown.length, "run")}`}
            runs={notKnown}
          />
        )}
        {rest && <p className="text-muted">{rest}</p>}
      </div>
    </Section>
  )
}

export function BrokenRuns({
  runs,
  children,
}: {
  runs: readonly KnownEffect[]
  children?: ReactNode
}) {
  return (
    <RunList
      icon={CircleX}
      className="border-fail"
      iconClassName="text-fail"
      title={`It breaks ${counted(runs.length, "known run")}`}
      runs={runs}
    >
      {children}
    </RunList>
  )
}

function RunList({
  icon: Icon,
  title,
  runs,
  className,
  iconClassName = "text-muted",
  children,
}: {
  icon: LucideIcon
  title: string
  runs: readonly KnownEffect[]
  className?: string
  iconClassName?: string
  children?: ReactNode
}) {
  return (
    <div
      className={cn(
        "rounded-xl border border-line px-4 pt-3 pb-3.5 text-sm",
        className
      )}
    >
      <p className="mb-2.5 flex items-center gap-2.5 font-medium">
        <Icon aria-hidden className={cn("size-4 shrink-0", iconClassName)} />
        {title}
      </p>
      <ul className="flex flex-col gap-3 pl-6.5 leading-normal wrap-anywhere">
        {runs.map((run) => (
          <li key={knownRunName(run)}>
            <p className="flex flex-wrap items-center gap-2">
              <span className="font-mono">{knownRunName(run)}</span>
              {run.suggested && <Tag className="font-sans">unconfirmed</Tag>}
            </p>
            {saidOf(run).map((said) => (
              <p key={said}>{said}</p>
            ))}
            {run.why && <p className="text-muted">Reason given: {run.why}</p>}
          </li>
        ))}
      </ul>
      {children}
    </div>
  )
}
