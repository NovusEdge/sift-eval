import { ChevronLeft } from "lucide-react"
import { useEffect, useEffectEvent, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { Tag } from "@/components/sift/Tag"
import { ApiError, fetchProposal, type Proposal } from "@/lib/api"
import { programName } from "@/lib/data/agentName"
import { useLiveApi } from "@/lib/live"
import { Link } from "@/lib/route"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"
import { useOpenEval } from "@/shell/connectedAgents"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { ProposalColumns } from "./ProposalColumns"
import { headerMeta } from "./page"
import { isClosed, STATE_LABELS } from "./proposalList"
import { graderToName, regradeCommand } from "./commands"

/** One proposal: what the agent wants to change, what it does, and the person's answer. */
export function ProposalScreen({ id }: { id: string }) {
  const { data, error, loading, refetch } = useLiveApi(
    () => fetchProposal(id),
    [id],
    "proposals"
  )
  const apply = (proposal: Proposal) => refetch(() => proposal)
  useAskAgainWhileGrading(data, error, refetch)

  if (data) {
    return <Loaded proposal={data} error={error} apply={apply} />
  }
  const code = error instanceof ApiError ? error.code : null
  if (code === "proposal_not_found" || code === "proposal_unreadable") {
    const title =
      code === "proposal_not_found" ? "Proposal not found" : error!.message
    return (
      <ScreenFrame title="Proposal" showFilters={false}>
        <div role="alert" className="m-auto max-w-lg text-center wrap-anywhere">
          <p>{title}</p>
          <p className="mt-3">
            <Link to="/eval/proposals" className="text-accent underline">
              Back to proposals
            </Link>
          </p>
        </div>
      </ScreenFrame>
    )
  }
  return (
    <ScreenFrame
      title="Proposal"
      // An open proposal brings its own bar, so the button would show for a moment only.
      hasRequestBar={!loading}
      showFilters={false}
      error={error}
      data={data}
      loading={
        loading && (
          <div className="flex flex-col gap-4">
            <Skeleton shape="block" height={96} />
            <Skeleton shape="block" height={240} />
          </div>
        )
      }
    />
  )
}

/** A regrade and a try write no event, so the page asks every 2 seconds while one runs. */
function useAskAgainWhileGrading(
  proposal: Proposal | null,
  error: Error | null,
  refetch: () => void
) {
  const tryout = proposal?.tryout
  const isRunning =
    (proposal?.regrade_progress?.remaining ?? 0) > 0 ||
    Boolean(tryout?.allowed_at && tryout.remaining > 0)
  const askAgain = useEffectEvent(() => {
    // A tab that shows again is brought up to date by its events stream.
    if (!document.hidden) refetch()
  })
  // Each answer or failure starts the next wait, so requests never pile up.
  useEffect(() => {
    if (!isRunning) return
    const timer = setTimeout(askAgain, 2000)
    return () => clearTimeout(timer)
  }, [isRunning, proposal, error])
}

function Loaded({
  proposal,
  error,
  apply,
}: {
  proposal: Proposal
  error: Error | null
  apply: (proposal: Proposal) => void
}) {
  // The revision the person reads stays until they ask for a newer one.
  const [read, setRead] = useState(() => latestOf(proposal))
  const found = proposal.revisions.findIndex(
    ({ digest }) => digest === read.revision.digest
  )
  const shown =
    found < 0
      ? read
      : { revision: proposal.revisions[found], number: found + 1 }

  const { name: evalName, entry, agents } = useOpenEval()
  const [connected] = agents
  const paths = shown.revision.files.map(({ path }) => path).join(" and ")
  const { title } = shown.revision
  const grader = graderToName(proposal.grader, entry?.grader ?? null)

  return (
    <ScreenFrame
      title={title ?? `Change to ${paths}`}
      documentTitle="Proposal"
      hasRequestBar={false}
      showFilters={false}
      error={error}
      data={proposal}
      titleAside={<StateTag state={proposal.state} />}
      back={<BackLink />}
      belowTitle={
        <Meta
          proposal={proposal}
          shown={shown.number}
          paths={title ? paths : null}
        />
      }
    >
      <ProposalColumns
        proposal={proposal}
        revision={shown.revision}
        onShowLatest={(latest) => setRead(latestOf(latest))}
        apply={apply}
        evalName={evalName ?? ""}
        agent={connected ? programName(connected.client) : null}
        grader={grader}
        command={
          entry && grader !== null ? regradeCommand(entry.path, grader) : null
        }
      />
    </ScreenFrame>
  )
}

const latestOf = ({ revisions }: Proposal) => ({
  revision: revisions[revisions.length - 1],
  number: revisions.length,
})

export function BackLink() {
  return (
    <Link
      to="/eval/proposals"
      className="-mb-2 inline-flex items-center gap-1 self-start text-sm text-muted hover:text-text"
    >
      <ChevronLeft aria-hidden className="size-4" />
      Proposals
    </Link>
  )
}

function Meta({
  proposal,
  shown,
  paths,
}: {
  proposal: Proposal
  shown: number
  /** The files it changes, when the title does not name them. */
  paths: string | null
}) {
  const now = useNow()
  return (
    <p className="-mt-2.5 text-sm wrap-anywhere text-muted">
      {paths && `Change to ${paths} · `}
      {headerMeta(proposal, shown, now)}
    </p>
  )
}

const STATE_COLOURS: Partial<Record<Proposal["state"], string>> = {
  open: "border-undecided text-undecided",
  sent_back: "text-text",
  accepted: "text-pass",
}

function StateTag({ state }: { state: Proposal["state"] }) {
  return (
    <Tag
      className={cn(
        "font-sans",
        STATE_COLOURS[state],
        isClosed(state) && "border-line"
      )}
    >
      {STATE_LABELS[state]}
    </Tag>
  )
}
