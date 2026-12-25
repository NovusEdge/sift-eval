import { Circle, CircleCheck } from "lucide-react"
import { useRef, useState } from "react"

import { HoverText } from "@/components/sift/HoverText"
import { AgentLogo } from "@/components/sift/ModelName"
import { programMark } from "@/components/sift/modelProvider"
import { PickTags } from "@/components/sift/PickTags"
import {
  ApiError,
  fetchProposal,
  type Proposal,
  reopenComment,
  resolveComment,
} from "@/lib/api"
import { agentNames } from "@/lib/data/agentName"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"
import { useOpenEval } from "@/shell/connectedAgents"

import { type Failure, savingFailure } from "./answering"
import { Notice } from "./effect/Notice"
import { type ShownComment, threadEntries } from "./page"
import { isClosed } from "./proposalList"

/** What was said about a proposal. A click on a comment's circle resolves or reopens it. */
export function Comments({
  proposal,
  apply,
}: {
  proposal: Proposal
  apply: (proposal: Proposal) => void
}) {
  const now = useNow()
  const { agents, areAgentsKnown } = useOpenEval()
  const connected = areAgentsKnown ? agents : null
  const { mark, sending, failure } = useMark(proposal, apply)
  // No agent can act on a closed one, so its comments stay as they were left.
  const canMark = !isClosed(proposal.state)
  return (
    <section>
      <h2 className="mb-2.5 text-base font-medium">Comments</h2>
      <ol className="flex flex-col gap-3.5">
        {threadEntries(proposal, now, connected).map((entry, index) => {
          const resolution = entry.comment?.resolution
          return (
            <li
              key={index}
              className="grid grid-cols-[18px_minmax(0,1fr)] gap-x-2"
            >
              <span className="flex h-5 items-center">
                {entry.agent !== null && <AgentMark agent={entry.agent} />}
                {entry.comment && (
                  <ResolveCircle
                    comment={entry.comment}
                    text={entry.text}
                    isSending={sending.includes(entry.comment.number)}
                    onClick={canMark ? mark : undefined}
                  />
                )}
              </span>
              <div className="min-w-0">
                <p className="wrap-anywhere *:mr-2.5">
                  <Speaker agent={entry.agent} />
                  <span className="text-xs leading-5 text-muted">
                    {entry.what}
                  </span>
                  {entry.stuck && (
                    <span className="text-xs leading-5 text-undecided">
                      {entry.stuck}
                    </span>
                  )}
                </p>
                {entry.text && (
                  <p
                    className={cn(
                      "mt-0.5 leading-relaxed wrap-anywhere whitespace-pre-wrap",
                      resolution && "text-muted"
                    )}
                  >
                    {entry.text}
                  </p>
                )}
                {entry.picks.length > 0 && (
                  <div className="mt-2">
                    <PickTags picks={entry.picks} />
                  </div>
                )}
                {resolution && (
                  <div className="mt-2 border-l-2 border-line pl-2.5 wrap-anywhere">
                    <p className="flex flex-wrap items-center gap-x-2 text-xs leading-5 text-muted">
                      {resolution.agent !== null && (
                        <AgentMark agent={resolution.agent} isSmall />
                      )}
                      <span>
                        {resolution.agent === null ? (
                          "You"
                        ) : (
                          <Speaker agent={resolution.agent} />
                        )}{" "}
                        {resolution.what}
                      </span>
                    </p>
                    {resolution.note && (
                      <p className="leading-relaxed">{resolution.note}</p>
                    )}
                  </div>
                )}
              </div>
            </li>
          )
        })}
      </ol>
      {failure && (
        <div role="alert" className="mt-3.5">
          <Notice tone={failure.tone} title={failure.title}>
            {failure.text}
          </Notice>
        </div>
      )}
    </section>
  )
}

export function AgentMark({
  agent,
  isSmall = false,
}: {
  agent: string
  isSmall?: boolean
}) {
  return (
    <AgentLogo
      program={agentNames(agent).command}
      className={isSmall ? "size-3.5" : "size-4.5"}
    />
  )
}

/** An agent with a logo is named by it, so its name is there for a screen reader only. */
function Speaker({ agent }: { agent: string | null }) {
  if (agent === null) return <span className="font-medium">You</span>
  const { program, command } = agentNames(agent)
  return (
    <span className={programMark(command) ? "sr-only" : "font-medium"}>
      {program || "Agent"}
    </span>
  )
}

function ResolveCircle({
  comment: { number, resolution },
  text,
  isSending,
  onClick,
}: {
  comment: ShownComment
  text: string
  isSending: boolean
  /** Left out where the comment can no longer be marked. */
  onClick?: (comment: ShownComment) => void
}) {
  const Icon = resolution ? CircleCheck : Circle
  const circle = (
    <Icon
      aria-hidden
      className={cn(
        "size-4.5",
        resolution
          ? "fill-accent text-accent [&>path]:stroke-surface"
          : onClick
            ? "text-undecided"
            : "text-muted"
      )}
    />
  )
  if (!onClick) return circle
  const label = resolution ? "Reopen" : "Resolve"
  return (
    <HoverText label={label} side="top">
      <button
        type="button"
        aria-label={text ? `${label}: ${text}` : `${label} the comment`}
        // Not `disabled`, which would take the focus from it.
        aria-disabled={isSending}
        onClick={() => onClick({ number, resolution })}
        // Larger than the circle, for a finger.
        className="relative cursor-pointer rounded-full after:absolute after:-inset-1.5 aria-disabled:animate-pulse aria-disabled:cursor-default"
      >
        {circle}
      </button>
    </HoverText>
  )
}

function useMark(proposal: Proposal, apply: (proposal: Proposal) => void) {
  const { id } = proposal
  const [sending, setSending] = useState<readonly number[]>([])
  const [failure, setFailure] = useState<Failure | null>(null)
  // One after another: each answer is the whole proposal, and a late one would undo the next.
  const last = useRef(Promise.resolve())

  function mark(comment: ShownComment) {
    if (sending.includes(comment.number)) return
    setSending((numbers) => [...numbers, comment.number])
    setFailure(null)
    last.current = last.current.then(() => send(comment))
  }

  async function send({ number, resolution }: ShownComment) {
    try {
      apply(await (resolution ? reopenComment : resolveComment)(id, number))
    } catch (error) {
      // An agent or another window was first. What the server has says so.
      const isBehind =
        error instanceof ApiError && error.code === "proposal_conflict"
      const fresh = isBehind
        ? await fetchProposal(id).catch(() => undefined)
        : undefined
      if (fresh) apply(fresh)
      else setFailure(savingFailure(error, "change"))
    } finally {
      setSending((numbers) => numbers.filter((other) => other !== number))
    }
  }

  return { mark, sending, failure }
}
