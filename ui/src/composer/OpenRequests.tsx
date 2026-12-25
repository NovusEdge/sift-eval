import { Clock, Undo2 } from "lucide-react"
import { useState } from "react"

import { HoverText } from "@/components/sift/HoverText"
import { fetchRequests, withdrawRequest } from "@/lib/api"
import { useLiveApi } from "@/lib/live"
import { Link, requestPath, useRoute } from "@/lib/route"
import { useNow } from "@/lib/useNow"
import { titleAndRest } from "@/screens/proposals/cardText"
import {
  hasLostItsAgent,
  openRequests,
  openRequestStatus,
  requestOutcome,
} from "@/screens/proposals/requestList"
import { AgentFace } from "@/shell/AgentFaces"
import { useOpenEval } from "@/shell/connectedAgents"

const PILL =
  "pointer-events-auto flex h-7 items-center rounded-full border border-line bg-raised px-2.5 text-xs shadow-lg hover:border-muted"

/**
 * Over the bar on every screen: the newest request that is still open, from the moment it is
 * sent until an agent answers it or the person withdraws it. `lastSent` is the id of the one
 * this bar sent last, which the list is read again for.
 */
export function OpenRequests({ lastSent }: { lastSent: string | null }) {
  const { data, refetch } = useLiveApi(
    () => fetchRequests(),
    [lastSent],
    "proposals"
  )
  const { agents, areAgentsKnown } = useOpenEval()
  const route = useRoute()
  const now = useNow(5_000)
  const [notWithdrawn, setNotWithdrawn] = useState<string | null>(null)
  const open = openRequests(data?.requests ?? [])
  const [newest] = open
  // The board has a card for each, and a request's own page is the request.
  const isShownByScreen =
    route.screen === "proposals" ||
    (route.screen === "request" && route.id === newest?.id)
  // Nor before the agents are known, when one that is taken would read as given up.
  if (!newest || isShownByScreen || !areAgentsKnown) return null

  const outcome = requestOutcome(newest, agents, now)
  const isWithAgent =
    newest.state === "taken" && !hasLostItsAgent(newest, agents)
  const more = open.length - 1

  async function withdraw(id: string) {
    setNotWithdrawn(null)
    try {
      await withdrawRequest(id)
    } catch (error) {
      setNotWithdrawn(error instanceof Error ? error.message : String(error))
    } finally {
      // A refusal can mean that the agent answered it meanwhile.
      refetch()
    }
  }

  return (
    <div className="flex max-w-full items-center gap-1.5">
      <Link
        to={requestPath(newest.id)}
        aria-label={`Your open request: ${titleAndRest(newest.text).title}`}
        className={`${PILL} min-w-0 gap-2 pl-1.5`}
      >
        {isWithAgent && newest.agent ? (
          <AgentFace
            client={newest.agent.split(" ")[0]}
            isWorking={outcome === null}
          />
        ) : (
          <Clock aria-hidden className="mx-0.5 size-3.5 shrink-0 text-muted" />
        )}
        <span className="truncate">{titleAndRest(newest.text).title}</span>
        <span
          // A stuck call can have a long name, so it gives way as the title does.
          className={
            outcome?.isStuck ? "truncate text-undecided" : "shrink-0 text-muted"
          }
        >
          {openRequestStatus(newest, agents, now)}
        </span>
      </Link>
      {outcome?.isStuck && (
        <HoverText label="Withdraw" side="top">
          <button
            type="button"
            aria-label="Withdraw the request"
            onClick={() => withdraw(newest.id)}
            className={`${PILL} shrink-0 cursor-pointer text-muted outline-ring hover:text-text focus-visible:outline-2`}
          >
            <Undo2 aria-hidden className="size-3.5" />
          </button>
        </HoverText>
      )}
      {notWithdrawn && (
        <span role="alert" className={`${PILL} min-w-0 text-fail`}>
          <span className="truncate">Not withdrawn: {notWithdrawn}</span>
        </span>
      )}
      {more > 0 && (
        <Link
          to="/eval/proposals"
          aria-label={`${more} more open ${more === 1 ? "request" : "requests"}`}
          className={`${PILL} shrink-0 text-muted`}
        >
          +{more}
        </Link>
      )}
    </div>
  )
}
