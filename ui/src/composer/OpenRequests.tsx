import { Clock } from "lucide-react"

import { fetchRequests } from "@/lib/api"
import { useLiveApi } from "@/lib/live"
import { Link, requestPath, useRoute } from "@/lib/route"
import { titleAndRest } from "@/screens/proposals/cardText"
import {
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
  const { data } = useLiveApi(() => fetchRequests(), [lastSent], "proposals")
  const { agents } = useOpenEval()
  const route = useRoute()
  const open = openRequests(data?.requests ?? [])
  const [newest] = open
  // The board has a card for each, and a request's own page is the request.
  const isShownByScreen =
    route.screen === "proposals" ||
    (route.screen === "request" && route.id === newest?.id)
  if (!newest || isShownByScreen) return null

  const isWithAgent =
    newest.state === "taken" && requestOutcome(newest, agents) === null
  const more = open.length - 1
  return (
    <div className="flex max-w-full items-center gap-1.5">
      <Link
        to={requestPath(newest.id)}
        aria-label={`Your open request: ${titleAndRest(newest.text).title}`}
        className={`${PILL} min-w-0 gap-2 pl-1.5`}
      >
        {newest.state === "taken" && newest.agent ? (
          <AgentFace
            client={newest.agent.split(" ")[0]}
            isWorking={isWithAgent}
          />
        ) : (
          <Clock aria-hidden className="mx-0.5 size-3.5 shrink-0 text-muted" />
        )}
        <span className="truncate">{titleAndRest(newest.text).title}</span>
        <span className="shrink-0 text-muted">
          {openRequestStatus(newest, agents)}
        </span>
      </Link>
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
