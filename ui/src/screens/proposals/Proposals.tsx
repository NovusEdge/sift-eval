import { ChevronRight } from "lucide-react"

import { CopyText } from "@/components/sift/CopyText"
import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchProposals, type ProposalEntry } from "@/lib/api"
import { useLiveApi } from "@/lib/live"
import { evalIn, Link, proposalPath, usePathname } from "@/lib/route"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"
import { useAgentsData } from "@/shell/connectedAgents"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { connectCommands } from "./commands"
import { Notice } from "./effect/Notice"
import { groupProposals, listEffect, rowMeta } from "./proposalList"

/** Every change to a grader that an agent proposed for this eval. */
export function Proposals() {
  const { data, error, loading } = useLiveApi(
    () => fetchProposals(),
    [],
    "proposals"
  )
  return (
    <ScreenFrame
      title="Proposals"
      showFilters={false}
      error={error}
      data={data}
      loading={loading && <Skeleton shape="block" height={180} />}
    >
      {data && (
        <div className="flex flex-col gap-7">
          <Unreadable messages={data.unreadable} />
          {data.proposals.length === 0 ? (
            <NoProposals />
          ) : (
            <Groups entries={data.proposals} />
          )}
        </div>
      )}
    </ScreenFrame>
  )
}

function Unreadable({ messages }: { messages: string[] }) {
  if (messages.length === 0) return null
  const count = messages.length
  return (
    <Notice
      tone="error"
      title={`${count} ${count === 1 ? "proposal" : "proposals"} cannot be read`}
    >
      {messages.map((message) => (
        <p key={message}>{message}</p>
      ))}
    </Notice>
  )
}

function Groups({ entries }: { entries: ProposalEntry[] }) {
  const { waiting, sentBack, closed } = groupProposals(entries)
  return (
    <>
      <Group title="Waiting for you" entries={waiting} isWaiting />
      <Group title="Sent back to the agent" entries={sentBack} />
      <Group title="Closed" entries={closed} isClosed />
    </>
  )
}

function Group({
  title,
  entries,
  isWaiting = false,
  isClosed = false,
}: {
  title: string
  entries: ProposalEntry[]
  isWaiting?: boolean
  isClosed?: boolean
}) {
  const now = useNow()
  if (entries.length === 0) return null
  return (
    <section aria-label={title}>
      <h2 className="mb-2.5 text-base font-medium">
        {title}
        <span
          className={cn(
            "ml-2 font-mono text-sm font-normal",
            isWaiting ? "text-undecided" : "text-muted"
          )}
        >
          {entries.length}
        </span>
      </h2>
      <ul className="divide-y divide-line rounded-sm border border-line">
        {entries.map((entry) => (
          <li key={entry.id}>
            <Row entry={entry} now={now} isClosed={isClosed} />
          </li>
        ))}
      </ul>
    </section>
  )
}

function Row({
  entry,
  now,
  isClosed,
}: {
  entry: ProposalEntry
  now: number
  isClosed: boolean
}) {
  const { title, basis } = listEffect(entry)
  return (
    <Link
      to={proposalPath(entry.id)}
      className="grid grid-cols-[minmax(0,1fr)_minmax(0,170px)_16px] items-center gap-6 px-4 py-3.5 text-sm hover:bg-raised"
    >
      <span className="flex min-w-0 flex-col gap-1">
        <span className={cn("truncate", isClosed && "text-muted")}>
          {entry.reason.split("\n")[0]}
        </span>
        <span className="text-xs wrap-anywhere text-muted">
          {rowMeta(entry, now)}
        </span>
      </span>
      <span className="flex min-w-0 flex-col gap-1">
        <span className={isClosed ? "text-muted" : "font-medium"}>{title}</span>
        {basis && <span className="text-xs text-muted">{basis}</span>}
      </span>
      <ChevronRight aria-hidden className="size-4 text-muted" />
    </Link>
  )
}

function NoProposals() {
  const evalName = evalIn(usePathname())
  const { evals } = useAgentsData()
  const path =
    evals.find((entry) => entry.name === evalName)?.path ?? "/path/to/evals"
  return (
    <div className="rounded-sm border border-dashed border-line px-6 py-7 text-sm">
      <p className="font-medium">No proposals yet</p>
      <p className="mt-1 max-w-2xl text-muted">
        An agent with sift's tools can propose a change to a grader. You accept
        it here, or send it back. To connect one, run:
      </p>
      <div className="mt-3 flex max-w-2xl flex-col gap-2">
        {connectCommands(path).map((command) => (
          <CopyText key={command} text={command} />
        ))}
      </div>
    </div>
  )
}
