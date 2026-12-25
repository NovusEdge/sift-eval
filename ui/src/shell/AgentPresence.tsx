import { PulsingBorder } from "@paper-design/shaders-react"
import { useReducedMotion } from "motion/react"
import { useEffect, useRef, useState } from "react"
import { createPortal } from "react-dom"

import { rgb, usePalette } from "@/components/dither-kit/palette"
import { markSelector } from "@/composer/pickable"
import type { AgentCall, ConnectedAgent } from "@/lib/api"
import { callSentence, isDoing, servesEval } from "@/lib/data/agentCalls"
import { programName } from "@/lib/data/agentName"
import { proposalPath } from "@/lib/route"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"

import { AgentFace } from "./AgentFaces"
import { useAgentsData, useOpenEval } from "./connectedAgents"
import { PRESENCE_BOX, presenceOf } from "./presence"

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
/** Between the thing and its frame, so that the line does not touch a name's letters. */
const ROOM_PX = 4
const GLOW_PX = 14
const LINE_PX = 2
const CORNER_PX = 4
/** Larger than the thing on every side, for the glow that reaches past the border. */
const GLOW_BOX = {
  position: "absolute",
  inset: -GLOW_PX,
  width: `calc(100% + ${2 * GLOW_PX}px)`,
  height: `calc(100% + ${2 * GLOW_PX}px)`,
} as const

/**
 * The shader's sizes are shares of its canvas, and its border is at 60% of the canvas unless
 * told otherwise. These put the line on the thing's own edge at one width and corner for a
 * thing of any size.
 */
function borderOn({ width, height }: { width: number; height: number }) {
  const canvas = { width: width + 2 * GLOW_PX, height: height + 2 * GLOW_PX }
  const shorter = Math.min(canvas.width, canvas.height)
  return {
    scale: 1,
    marginLeft: GLOW_PX / canvas.width,
    marginRight: GLOW_PX / canvas.width,
    marginTop: GLOW_PX / canvas.height,
    marginBottom: GLOW_PX / canvas.height,
    // The shader takes a quarter of this share of the shorter side as the line's width.
    thickness: (4 * LINE_PX) / shorter,
    roundness: Math.min(1, (2 * CORNER_PX) / Math.min(width, height)),
  }
}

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
  // In whole pixels, so that the shader's sizes change only when the thing's size does.
  const [size, setSize] = useState({ width: 0, height: 0 })
  const { accent } = usePalette()
  const isMotionReduced = useReducedMotion()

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
        const width = Math.round(rect.width + 2 * ROOM_PX)
        const height = Math.round(rect.height + 2 * ROOM_PX)
        box.style.transform = `translate(${rect.left - ROOM_PX}px, ${rect.top - ROOM_PX}px)`
        box.style.width = `${width}px`
        box.style.height = `${height}px`
        // On a corner the face would cover the words of something as small as a name.
        box.dataset.small = rect.width < SMALL_PX ? "true" : ""
        setSize((last) =>
          last.width === width && last.height === height
            ? last
            : { width, height }
        )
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
      // The quiet frame's moving border is `.agent-presence` in index.css.
      className={cn(
        "group pointer-events-none fixed top-0 left-0 z-30 rounded-sm",
        isNear && "agent-presence"
      )}
    >
      {!isNear && size.width > 0 && (
        // A WebGL canvas each, and a browser allows about 16: only the exact thing gets one.
        <PulsingBorder
          {...borderOn(size)}
          colors={[rgb(accent.fill), rgb(accent.star)]}
          colorBack="#00000000"
          // The library does not read the system's setting itself.
          speed={isMotionReduced ? 0 : 1.2}
          softness={0.8}
          intensity={0.35}
          bloom={0.45}
          spots={3}
          spotSize={0.45}
          pulse={0.35}
          smoke={0.3}
          smokeSize={0.5}
          style={GLOW_BOX}
        />
      )}
      <span
        role="img"
        aria-label={doing}
        title={doing}
        className={cn(
          // The ring that spins round the face is `.agent-presence-face` in index.css.
          "agent-presence-face pointer-events-auto absolute -top-3 -right-3 flex rounded-full bg-surface group-data-[bare=true]:hidden",
          "group-data-[small=true]:top-1/2 group-data-[small=true]:right-auto group-data-[small=true]:left-full group-data-[small=true]:ml-2.5 group-data-[small=true]:-translate-y-1/2",
          isNear && "scale-75"
        )}
      >
        <AgentFace client={agent.client} isWorking />
      </span>
    </div>,
    document.body
  )
}
