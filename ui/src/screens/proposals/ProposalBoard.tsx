import {
  CircleCheck,
  CircleDashed,
  CircleDot,
  type LucideIcon,
} from "lucide-react"
import { motion, useReducedMotion } from "motion/react"
import { type ReactNode, useState } from "react"

import { Button } from "@/components/ui/button"
import type { ProposalEntry } from "@/lib/api"
import { Link, proposalPath } from "@/lib/route"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"

import { signsTitle } from "./effect/outcomes"
import {
  cardMeta,
  cardNote,
  groupProposals,
  isClosed,
  listEffect,
} from "./proposalList"

const CLOSED_AT_FIRST = 3

/**
 * A column for each step. A card cannot be dragged: its column follows its state, and an
 * answer such as accepting is given on the proposal's page, which says what it would run.
 */
export function ProposalBoard({ entries }: { entries: ProposalEntry[] }) {
  const { waiting, withAgent, closed } = groupProposals(entries)
  const [showsAll, setShowsAll] = useState(false)
  const shown = showsAll ? closed : closed.slice(0, CLOSED_AT_FIRST)
  const more = closed.length - shown.length
  return (
    <div className="@container">
      <div className="grid grid-cols-1 items-start gap-x-4 gap-y-7 @3xl:grid-cols-3">
        <Column
          title="With the agent"
          icon={CircleDashed}
          iconClass="text-accent"
          count={withAgent.length}
          entries={withAgent}
          empty="Proposals you send back wait here for a new revision."
        />
        <Column
          title="Waiting for you"
          icon={CircleDot}
          iconClass="text-undecided"
          countClass={waiting.length > 0 ? "text-undecided" : undefined}
          count={waiting.length}
          entries={waiting}
          empty="No proposal waits for your answer."
          // Under each other, what needs an answer comes first.
          className="order-first @3xl:order-none"
        />
        <Column
          title="Closed"
          icon={CircleCheck}
          iconClass="text-muted"
          count={closed.length}
          entries={shown}
          empty="Nothing accepted, rejected or withdrawn yet."
        >
          {more > 0 && (
            <Button
              variant="ghost"
              size="sm"
              className="self-start"
              onClick={() => setShowsAll(true)}
            >
              Show {more} more
            </Button>
          )}
        </Column>
      </div>
    </div>
  )
}

function Column({
  title,
  icon: Icon,
  iconClass,
  count,
  countClass = "text-muted",
  entries,
  empty,
  className,
  children,
}: {
  title: string
  icon: LucideIcon
  iconClass: string
  count: number
  countClass?: string
  entries: ProposalEntry[]
  empty: string
  className?: string
  children?: ReactNode
}) {
  const now = useNow()
  const isMotionReduced = useReducedMotion()
  return (
    <section
      aria-label={title}
      className={cn("flex min-w-0 flex-col gap-2", className)}
    >
      <h2 className="flex h-8 items-center gap-2 text-sm font-medium">
        <Icon aria-hidden className={cn("size-3.5 shrink-0", iconClass)} />
        {title}
        <span className={cn("font-mono font-normal", countClass)}>{count}</span>
      </h2>
      {entries.length === 0 ? (
        <p className="rounded-md border border-dashed border-line p-3 text-xs text-muted">
          {empty}
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {entries.map((entry) => (
            // The shared id lets a card travel to its new column when its state changes.
            <motion.li
              key={entry.id}
              layout={isMotionReduced ? false : "position"}
              layoutId={isMotionReduced ? undefined : entry.id}
              transition={{ duration: 0.25, ease: "easeOut" }}
            >
              <Card entry={entry} now={now} />
            </motion.li>
          ))}
        </ul>
      )}
      {children}
    </section>
  )
}

function Card({ entry, now }: { entry: ProposalEntry; now: number }) {
  const { title, basis } = listEffect(entry)
  const note = cardNote(entry)
  const isDone = isClosed(entry.state)
  return (
    <Link
      to={proposalPath(entry.id)}
      className={cn(
        "flex flex-col gap-2.5 rounded-md border border-line p-3 text-sm hover:border-muted",
        isDone ? "text-muted" : "bg-raised"
      )}
    >
      <span className="text-xs text-muted">{cardMeta(entry, now)}</span>
      <span className="line-clamp-4 leading-normal wrap-anywhere">
        {entry.reason.split("\n")[0]}
      </span>
      <span className="flex flex-col gap-1.5 border-t border-line pt-2.5 text-xs text-muted">
        <span>
          <span className={cn("font-medium", !isDone && "text-text")}>
            {title}
          </span>
          {basis && ` ${isDone ? "· " : ""}${basis}`}
        </span>
        {entry.state === "open" && entry.signs > 0 && (
          <span className="text-undecided">{signsTitle(entry.signs)}</span>
        )}
        {note && <span className="line-clamp-2 wrap-anywhere">{note}</span>}
      </span>
    </Link>
  )
}
