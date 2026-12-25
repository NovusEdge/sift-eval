import { useEffect, useRef, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { formatAgo } from "@/components/sift/format"
import { PickTags } from "@/components/sift/PickTags"
import { Button } from "@/components/ui/button"
import { placeOf, placeText } from "@/composer/place"
import { type AgentRequest, fetchRequests, withdrawRequest } from "@/lib/api"
import { servesEval } from "@/lib/data/agentCalls"
import { agentNames } from "@/lib/data/agentName"
import { useLiveApi } from "@/lib/live"
import {
  goToAddress,
  inEval,
  Link,
  proposalPath,
  usePathname,
} from "@/lib/route"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"
import { AgentSection } from "@/shell/AgentLine"
import { useAgentsData, useOpenEval } from "@/shell/connectedAgents"
import { useEvalData } from "@/shell/evalData"
import { REQUEST_BOX } from "@/shell/presence"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { requestPrompt } from "./commands"
import { AgentMark } from "./Comments"
import { ContinueNotice } from "./ContinueNotice"
import { AgentText } from "./Discussion"
import { Notice } from "./effect/Notice"
import { BackLink } from "./ProposalScreen"
import {
  inOrderAsked,
  isOpenRequest,
  requestMeta,
  requestOutcome,
} from "./requestList"

/**
 * The conversation with the agent on this eval: everything the person asked, the oldest
 * first, and what came of each. `id` is the message the page was opened for.
 */
export function RequestScreen({ id }: { id: string }) {
  const { data, error, loading, refetch } = useLiveApi(
    () => fetchRequests(),
    [],
    "proposals"
  )
  const { areAgentsKnown } = useOpenEval()
  // What the page says of a taken request follows whether its agent is still connected.
  const requests = areAgentsKnown ? data?.requests : undefined
  const isMissing = requests && !requests.some((each) => each.id === id)

  if (isMissing) {
    return (
      <ScreenFrame title="Chat" showFilters={false}>
        <div role="alert" className="m-auto max-w-lg text-center wrap-anywhere">
          <p>Request not found</p>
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
      title="Chat"
      showFilters={false}
      error={error}
      data={requests ?? null}
      loading={
        (loading || !areAgentsKnown) && <Skeleton shape="block" height={180} />
      }
      back={<BackLink />}
    >
      {requests && (
        <Conversation
          requests={inOrderAsked(requests)}
          openedFor={id}
          onChanged={() => refetch()}
        />
      )}
    </ScreenFrame>
  )
}

function Conversation({
  requests,
  openedFor,
  onChanged,
}: {
  requests: readonly AgentRequest[]
  openedFor: string
  onChanged: () => void
}) {
  const { name: evalName, agents } = useOpenEval()
  const { evals } = useAgentsData()
  const now = useNow(5_000)
  const messages = useRef(new Map<string, HTMLLIElement>())
  const newest = requests.at(-1)?.id
  const shown = useRef({ openedFor: "", newest })

  // The message the page was opened for, and from then on each one the person sends.
  useEffect(() => {
    const before = shown.current
    const target =
      before.openedFor !== openedFor
        ? openedFor
        : before.newest !== newest
          ? newest
          : undefined
    shown.current = { openedFor, newest }
    if (target)
      messages.current.get(target)?.scrollIntoView({ block: "center" })
  }, [openedFor, newest])

  // The agent that works on the newest message it holds, with its latest calls to sift.
  const worked = requests.findLast(({ state }) => state === "taken")
  const holder = worked && agents.find(({ id }) => id === worked.agent_id)

  return (
    <div className="@container">
      <div
        className={cn(
          "grid items-start gap-4",
          holder ? "@4xl:grid-cols-[minmax(0,1fr)_24rem]" : "max-w-3xl"
        )}
      >
        <ol className="flex min-w-0 flex-col gap-8">
          {requests.map((request) => (
            <li
              key={request.id}
              ref={(element) => {
                if (element) messages.current.set(request.id, element)
                else messages.current.delete(request.id)
              }}
              className="flex flex-col gap-3"
            >
              <Exchange request={request} now={now} onChanged={onChanged} />
            </li>
          ))}
        </ol>
        {holder && (
          // Not told apart: which of its calls are for this message.
          <div className="overflow-hidden rounded-xl border border-line bg-surface text-sm @4xl:sticky @4xl:top-0">
            <AgentSection
              agent={holder}
              here={{ evalName, now }}
              servesOneEval={
                evals.filter(({ path }) => servesEval(holder.paths, path))
                  .length === 1
              }
              onFollow={() => {}}
            />
          </div>
        )}
      </div>
    </div>
  )
}

/** One message of the person's, and under it the agent's answer or what it waits for. */
function Exchange({
  request,
  now,
  onChanged,
}: {
  request: AgentRequest
  now: number
  onChanged: () => void
}) {
  const { name: evalName, agents, started } = useOpenEval()
  const [isSending, setSending] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const outcome = requestOutcome(request, agents, now, started)
  const isOpen = isOpenRequest(request)
  // With an agent that sift starts, there is nothing for the person to connect or prompt.
  const hasNoAgent = isOpen && agents.length === 0 && !started

  async function withdraw() {
    setSending(true)
    setFailure(null)
    try {
      await withdrawRequest(request.id)
    } catch (error) {
      setFailure(error instanceof Error ? error.message : String(error))
    } finally {
      setSending(false)
      // A refusal can mean that the agent answered it meanwhile.
      onChanged()
    }
  }

  return (
    <>
      <div className="flex max-w-[min(100%,40rem)] flex-col items-end gap-1.5 self-end">
        <section
          aria-label="Your message"
          // What an agent's frame goes round while it works on the request.
          {...{ [REQUEST_BOX]: request.id }}
          className="flex flex-col gap-3 rounded-2xl rounded-br-md border border-accent/30 bg-accent/10 px-4 py-3 text-base"
        >
          <p className="leading-relaxed wrap-anywhere whitespace-pre-wrap">
            {request.text}
          </p>
          <PickTags picks={request.picks} />
        </section>
        <Meta request={request} now={now} />
      </div>
      {request.state === "declined" && (
        <FromTheAgent request={request} now={now}>
          <Answer text={request.reason} />
        </FromTheAgent>
      )}
      {request.state === "answered" && request.proposal_id && (
        <FromTheAgent request={request} now={now}>
          <p className="leading-relaxed">It proposes a change.</p>
          <Button
            size="lg"
            nativeButton={false}
            className="self-start"
            render={<Link to={proposalPath(request.proposal_id)} />}
          >
            Show the proposal
          </Button>
        </FromTheAgent>
      )}
      {isOpen && (
        <div className="flex max-w-[min(100%,40rem)] flex-col items-start gap-3 text-sm">
          <p
            role="status"
            className={cn(
              "wrap-anywhere",
              outcome?.isStuck ? "text-undecided" : "text-muted"
            )}
          >
            {outcome?.basis ??
              `${agentNames(request.agent ?? "").program} is working on it`}
          </p>
          {(hasNoAgent || outcome?.idleAgent) && (
            <ContinueNotice
              what="your request"
              prompt={requestPrompt(request.id, evalName ?? "")}
              idleAgent={outcome?.idleAgent}
            />
          )}
          {failure && (
            <div role="alert">
              <Notice tone="error" title="It was not withdrawn">
                <p>{failure}</p>
              </Notice>
            </div>
          )}
          <Button variant="outline" disabled={isSending} onClick={withdraw}>
            Withdraw
          </Button>
        </div>
      )}
    </>
  )
}

function Meta({ request, now }: { request: AgentRequest; now: number }) {
  const place = placeOf(request.page)
  const address = inEval(request.page, usePathname())
  return (
    <p className="text-xs wrap-anywhere text-muted">
      {request.state === "withdrawn" ? "Withdrawn " : ""}
      {requestMeta(request, now)}
      {place && (
        <>
          {" · written on "}
          <a
            href={address}
            onClick={(event) => {
              const opensElsewhere =
                event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
              if (opensElsewhere) return
              event.preventDefault()
              goToAddress(address)
            }}
            className="underline hover:text-text"
          >
            {placeText(place)}
          </a>
        </>
      )}
    </p>
  )
}

function FromTheAgent({
  request,
  now,
  children,
}: {
  request: AgentRequest
  now: number
  children: React.ReactNode
}) {
  const agent = request.agent ?? ""
  return (
    <section
      aria-label="The agent's answer"
      className="flex max-w-[min(100%,44rem)] flex-col gap-2.5 self-start rounded-2xl rounded-bl-md border border-line bg-surface px-4 py-3 text-base"
    >
      <h2 className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        <AgentMark agent={agent} />
        <span className="font-medium">
          {agentNames(agent).program || "The agent"}
        </span>
        {request.ended_at && (
          <span className="text-xs text-muted">
            {formatAgo(request.ended_at, now)}
          </span>
        )}
      </h2>
      {children}
    </section>
  )
}

function Answer({ text }: { text: string }) {
  // Its text names trials by their ids, which link to them.
  const trials = useEvalData().trials.data ?? []
  return <AgentText text={text} trials={trials} />
}
