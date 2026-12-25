import { useEffect, useRef } from "react"
import { createPortal } from "react-dom"

import { markSelector } from "@/composer/pickable"
import type { AgentCall, ConnectedAgent } from "@/lib/api"
import { callSentence, isDoing, servesEval } from "@/lib/data/agentCalls"
import { programName } from "@/lib/data/agentName"
import { proposalPath } from "@/lib/route"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"

import { AgentFace } from "./AgentFaces"
import { useAgentsData, useOpenEval } from "./connectedAgents"
import { presenceOf } from "./presence"

/**
 * Where the agents on the open eval are at work: a frame with the agent's face on the thing
 * its latest call names, and a quieter mark on what that thing belongs to.
 */
export function AgentPresence() {
  const { name: evalName, agents } = useOpenEval()
  const { evals } = useAgentsData()
  const now = useNow(5_000)

  const present = agents.flatMap((agent) => {
    const call = agent.calls?.at(-1)
    if (!call || !isDoing(agent, now)) return []
    // As on the agent line: a call that names no eval is about the only one it serves.
    const named = call.about.eval_name
    const servesOne =
      evals.filter(({ path }) => servesEval(agent.paths, path)).length === 1
    if (!(named ? named === evalName : servesOne)) return []
    return [{ agent, call, ...presenceOf(call) }]
  })
  if (present.length === 0) return null

  return present.flatMap(({ agent, call, mark, proposalId, near }) => {
    const exact = mark
      ? markSelector(mark)
      : proposalId && `a[href$="${CSS.escape(proposalPath(proposalId))}"]`
    const places = [
      ...(exact ? [{ selector: exact, isNear: false }] : []),
      ...near.map((owner) => ({ selector: markSelector(owner), isNear: true })),
    ]
    return places.map((place) => (
      <PresenceFrame
        key={`${agent.id} ${place.selector}`}
        {...place}
        agent={agent}
        call={call}
      />
    ))
  })
}

const SMALL_PX = 240

/** Follows the first thing on the page that the selector finds, and hides while none is. */
function PresenceFrame({
  selector,
  isNear,
  agent,
  call,
}: {
  selector: string
  /** On what the thing belongs to, where the frame is quieter and the face smaller. */
  isNear: boolean
  agent: ConnectedAgent
  call: AgentCall
}) {
  const frame = useRef<HTMLDivElement>(null)

  // The thing can come and go with a filter, a page of a table or another screen.
  useEffect(() => {
    let request = 0
    function place() {
      const box = frame.current!
      const rect = document.querySelector(selector)?.getBoundingClientRect()
      box.hidden = !rect || rect.width === 0
      if (rect) {
        box.style.transform = `translate(${rect.left}px, ${rect.top}px)`
        box.style.width = `${rect.width}px`
        box.style.height = `${rect.height}px`
        // On a corner the face would cover the words of something as small as a name.
        box.dataset.small = rect.width < SMALL_PX ? "true" : ""
      }
      request = requestAnimationFrame(place)
    }
    place()
    return () => cancelAnimationFrame(request)
  }, [selector])

  const doing = `${programName(agent.client)} is ${callSentence(call, "present")}`
  return createPortal(
    <div
      ref={frame}
      hidden
      data-near={isNear || undefined}
      // The moving border and the glow are `.agent-presence` in index.css.
      className="agent-presence group pointer-events-none fixed top-0 left-0 z-30 rounded-sm"
    >
      <span
        role="img"
        aria-label={doing}
        title={doing}
        className={cn(
          "pointer-events-auto absolute -top-3 -right-3 flex rounded-full bg-surface ring-2 ring-accent",
          "group-data-[small=true]:top-1/2 group-data-[small=true]:right-auto group-data-[small=true]:left-full group-data-[small=true]:ml-2 group-data-[small=true]:-translate-y-1/2",
          isNear && "scale-75 ring-1 ring-accent/60"
        )}
      >
        <AgentFace client={agent.client} isWorking />
      </span>
    </div>,
    document.body
  )
}
