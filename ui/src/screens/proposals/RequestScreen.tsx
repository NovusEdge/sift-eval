import { useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { PickTags } from "@/components/sift/PickTags"
import { Tag } from "@/components/sift/Tag"
import { Button } from "@/components/ui/button"
import { type AgentRequest, fetchRequests, withdrawRequest } from "@/lib/api"
import { servesEval } from "@/lib/data/agentCalls"
import { useLiveApi } from "@/lib/live"
import { placeOf, placeText } from "@/composer/place"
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
import { ScreenFrame } from "@/shell/ScreenFrame"

import { titleAndRest } from "./cardText"
import { requestPrompt } from "./commands"
import { ContinueNotice } from "./ContinueNotice"
import { Notice } from "./effect/Notice"
import { BackLink } from "./ProposalScreen"
import {
  hasLostItsAgent,
  isOpenRequest,
  requestMeta,
  requestOutcome,
} from "./requestList"

const STATE_LABELS: Record<AgentRequest["state"], string> = {
  asked: "Asked",
  taken: "With the agent",
  answered: "Answered",
  declined: "Closed by the agent",
  withdrawn: "Withdrawn",
}

/** One request: what the person asked, what keeps it waiting, and the agent that has it. */
export function RequestScreen({ id }: { id: string }) {
  const { data, error, loading, refetch } = useLiveApi(
    () => fetchRequests(),
    [],
    "proposals"
  )
  const { agents, areAgentsKnown } = useOpenEval()
  // What the page says of a taken request follows whether its agent is still connected.
  const requests = areAgentsKnown ? data?.requests : undefined
  const request = requests?.find((each) => each.id === id)

  if (requests && !request) {
    return (
      <ScreenFrame title="Request" showFilters={false}>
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
      title={request ? titleAndRest(request.text).title : "Request"}
      documentTitle="Request"
      showFilters={false}
      error={error}
      data={request ?? null}
      loading={
        (loading || !areAgentsKnown) && <Skeleton shape="block" height={180} />
      }
      titleAside={
        request && (
          <Tag className="font-sans">
            {
              STATE_LABELS[
                hasLostItsAgent(request, agents) ? "asked" : request.state
              ]
            }
          </Tag>
        )
      }
      back={<BackLink />}
      belowTitle={request && <Meta request={request} />}
    >
      {request && <Loaded request={request} onChanged={() => refetch()} />}
    </ScreenFrame>
  )
}

function Meta({ request }: { request: AgentRequest }) {
  const now = useNow()
  const place = placeOf(request.page)
  const address = inEval(request.page, usePathname())
  return (
    <p className="-mt-2.5 text-sm wrap-anywhere text-muted">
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

function Loaded({
  request,
  onChanged,
}: {
  request: AgentRequest
  onChanged: () => void
}) {
  const { name: evalName, agents } = useOpenEval()
  const { evals } = useAgentsData()
  const now = useNow(5_000)
  const [isSending, setSending] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const outcome = requestOutcome(request, agents, now)
  const isOpen = isOpenRequest(request)
  const holder =
    request.state === "taken"
      ? agents.find(({ id }) => id === request.agent_id)
      : undefined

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
    <div className="@container">
      <div
        className={cn(
          "grid items-start gap-4",
          holder ? "@4xl:grid-cols-[minmax(0,1fr)_24rem]" : "max-w-3xl"
        )}
      >
        <section
          aria-label="Your message"
          className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-6 text-sm"
        >
          <p className="leading-relaxed wrap-anywhere whitespace-pre-wrap">
            {request.text}
          </p>
          <PickTags picks={request.picks} />
          {isOpen && agents.length === 0 ? (
            <ContinueNotice
              what="your request"
              prompt={requestPrompt(request.id, evalName ?? "")}
            />
          ) : (
            outcome && (
              <p
                className={cn(
                  "border-t border-line pt-4 wrap-anywhere",
                  outcome.isStuck ? "text-undecided" : "text-muted"
                )}
              >
                {outcome.title && (
                  <span className="font-medium text-text">{outcome.title}</span>
                )}
                {outcome.title && outcome.basis && ": "}
                {outcome.basis}
              </p>
            )
          )}
          {failure && (
            <div role="alert">
              <Notice tone="error" title="It was not withdrawn">
                <p>{failure}</p>
              </Notice>
            </div>
          )}
          {(isOpen || request.proposal_id) && (
            <div className="flex gap-2">
              {request.proposal_id && (
                <Button
                  size="lg"
                  nativeButton={false}
                  render={<Link to={proposalPath(request.proposal_id)} />}
                >
                  Show the proposal
                </Button>
              )}
              {isOpen && (
                <Button
                  variant="outline"
                  size="lg"
                  disabled={isSending}
                  onClick={withdraw}
                >
                  Withdraw
                </Button>
              )}
            </div>
          )}
        </section>
        {holder && (
          // Its latest calls to sift, of which the request's own are not told apart.
          <div className="overflow-hidden rounded-xl border border-line bg-surface text-sm">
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
