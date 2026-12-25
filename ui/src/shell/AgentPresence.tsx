import { type CSSProperties, useEffect, useRef } from "react"
import { createPortal } from "react-dom"

import { AgentLogo } from "@/components/sift/ModelName"
import { markSelector } from "@/composer/pickable"
import type { AgentCall, ConnectedAgent } from "@/lib/api"
import { callSentence, isDoing, servesEval } from "@/lib/data/agentCalls"
import { programCommand, programName } from "@/lib/data/agentName"
import { proposalPath } from "@/lib/route"
import { useNow } from "@/lib/useNow"

import { AgentActions } from "./AgentLine"
import { useAgentsData, useOpenEval } from "./connectedAgents"
import { agentColors, PRESENCE_BOX, presenceOf } from "./presence"

/**
 * Where the agents on the open eval are at work: a frame with the agent's flag on the thing
 * its latest call names, and a quieter frame on what that thing belongs to.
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

  const colors = agentColors(agents)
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
        color={colors.get(agent.id)}
        here={{ evalName, now }}
      />
    ))
  })
}

/** Between the thing and its frame, so that the line does not touch a name's letters. */
const ROOM_PX = 4

/** Follows the first thing on the page that the selector finds, and hides while none is. */
function PresenceFrame({
  selector,
  isNear,
  agent,
  call,
  color,
  here,
}: {
  /** The open eval and the time, for the list of actions the flag opens. */
  here: { evalName: string | null; now: number }
  selector: string
  /** On what the thing belongs to, where the frame is quieter and has no flag. */
  isNear: boolean
  agent: ConnectedAgent
  call: AgentCall
  /** The agent's own, which tells its frames from another agent's. */
  color: string | undefined
}) {
  const frame = useRef<HTMLDivElement>(null)

  // The thing can come and go with a filter, a page of a table or another screen.
  useEffect(() => {
    let request = 0
    function place() {
      const box = frame.current!
      const thing = document.querySelector(selector)
      const part = thing?.querySelector(`[${PRESENCE_BOX}]`)
      const rect = (part ?? thing)?.getBoundingClientRect()
      box.hidden = !rect || rect.width === 0
      box.dataset.bare = part ? "true" : ""
      if (rect) {
        box.style.transform = `translate(${rect.left - ROOM_PX}px, ${rect.top - ROOM_PX}px)`
        box.style.width = `${rect.width + 2 * ROOM_PX}px`
        box.style.height = `${rect.height + 2 * ROOM_PX}px`
      }
      request = requestAnimationFrame(place)
    }
    place()
    return () => cancelAnimationFrame(request)
  }, [selector])

  const program = programName(agent.client)
  const doing = `${program} is ${callSentence(call, "present")}`
  return createPortal(
    <div
      ref={frame}
      hidden
      data-near={isNear || undefined}
      style={{ "--presence-color": color } as CSSProperties}
      // The outline and the band of dots that sweeps through it are in index.css.
      className="agent-presence group pointer-events-none fixed top-0 left-0 z-30"
    >
      {!isNear && (
        // The frame takes no clicks, so that the thing under it works; the flag opens the
        // agent's latest actions, as its avatar in the title row does.
        <AgentActions
          agents={[agent]}
          here={here}
          side="bottom"
          align="start"
          aria-label={`${doing}. Show its latest actions`}
          title={doing}
          // A part of a thing, as a column head's logo, is too small to carry it.
          className="agent-presence-flag pointer-events-auto absolute bottom-full -left-[1.5px] flex h-5 items-center gap-1.5 rounded-t-md px-1.5 text-[11px] leading-4 font-medium group-data-[bare=true]:hidden"
        >
          <AgentLogo
            program={programCommand(agent.client)}
            className="size-3.5"
            fallback={program.slice(0, 1).toUpperCase()}
          />
          <span aria-hidden className="agent-presence-dots">
            <i />
            <i />
            <i />
          </span>
        </AgentActions>
      )}
    </div>,
    document.body
  )
}
