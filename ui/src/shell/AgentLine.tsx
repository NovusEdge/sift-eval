import { Popover } from "@base-ui/react/popover"
import { CircleDashed } from "lucide-react"
import { type ComponentProps, useState } from "react"

import { formatAgo } from "@/components/sift/format"
import { HoverText } from "@/components/sift/HoverText"
import { type ConnectedAgent, fetchRequests } from "@/lib/api"
import {
  callSentence,
  callTarget,
  callWords,
  connectedFor,
  foldCalls,
  type FoldedCall,
  isDoing,
  servesEval,
} from "@/lib/data/agentCalls"
import { agentNames, programName } from "@/lib/data/agentName"
import { useLiveApi } from "@/lib/live"
import { Link, requestPath } from "@/lib/route"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"
import { titleAndRest } from "@/screens/proposals/cardText"

import { AgentFace, AgentFaces } from "./AgentFaces"
import { AgentPicker } from "./AgentPicker"
import { recipientOf, useAgentsData, useOpenEval } from "./connectedAgents"

const LINES_SHOWN = 6

/** What the lines and links of a call need to know about the screen. */
type Here = {
  /** Null on the home. */
  evalName: string | null
  now: number
}

/** The agents that serve the open eval, or every agent on the home. Nothing without one. */
export function AgentLine({ isCompact }: { isCompact: boolean }) {
  const { agents } = useAgentsData()
  const { name: evalName, agents: onOpenEval } = useOpenEval()
  const now = useNow(5_000)

  const shown = evalName === null ? agents : onOpenEval
  if (shown.length === 0) return null

  const here = { evalName, now }
  const [first] = shown
  const isAlone = shown.length === 1
  const name = isAlone ? programName(first.client) : `${shown.length} agents`
  const status = isAlone ? agentStatus(first, here) : lastActionOf(shown, now)

  return (
    <AgentActions
      agents={shown}
      here={here}
      align="end"
      className="flex h-8 max-w-full min-w-0 items-center gap-2 rounded-lg border border-line bg-raised pr-2.5 pl-1 text-sm"
    >
      <AgentFaces agents={shown} now={now} />
      <span className="font-medium whitespace-nowrap">{name}</span>
      {!isCompact && (
        <span className="min-w-0 truncate text-xs text-muted">{status}</span>
      )}
    </AgentActions>
  )
}

const NO_AGENT = "No agent is connected. sift keeps your message until one is."

/**
 * The agents that serve the open eval, as the prompt bar shows them: without words. With
 * several, a click chooses which one gets the message.
 */
export function AgentsInBar({
  to,
  usual = null,
  onChoose,
}: {
  /** The id of the agent the person chose. */
  to: string | null
  /** The id of the one that gets the message without a choice. */
  usual?: string | null
  onChoose: (id: string | null) => void
}) {
  const { name: evalName, agents } = useOpenEval()
  const now = useNow(5_000)
  const here = { evalName, now }
  if (agents.length === 0) {
    return (
      <HoverText label={NO_AGENT} side="top">
        <span
          role="img"
          aria-label={NO_AGENT}
          tabIndex={0}
          className="rounded-full text-muted outline-ring focus-visible:outline-2"
        >
          <CircleDashed aria-hidden strokeWidth={1.25} className="size-6" />
        </span>
      </HoverText>
    )
  }
  if (agents.length > 1) {
    return (
      <AgentPicker
        agents={agents}
        chosen={recipientOf(agents, to, usual)}
        onChoose={onChoose}
        hasAnyone={!agents.some(({ id }) => id === usual)}
        statusOf={(agent) => agentStatus(agent, here)}
        now={now}
      />
    )
  }
  const name = programName(agents[0].client)
  return (
    <HoverText
      label={`${name} gets your message with its next call`}
      side="top"
    >
      <AgentActions
        agents={agents}
        here={here}
        side="top"
        align="start"
        aria-label={`Connected: ${name}`}
        className="flex rounded-full"
      >
        <AgentFaces agents={agents} now={now} />
      </AgentActions>
    </HoverText>
  )
}

/** A button that opens what the agents have been doing. */
export function AgentActions({
  agents,
  here,
  side,
  align,
  className,
  ...props
}: ComponentProps<typeof Popover.Trigger> &
  Pick<ComponentProps<typeof Popover.Positioner>, "side" | "align"> & {
    agents: readonly ConnectedAgent[]
    here: Here
    className: string
  }) {
  const { evals } = useAgentsData()
  const [isOpen, setOpen] = useState(false)
  // One with a single eval needs no `eval_name` in a call to say which it means.
  const servesOneEval = (agent: ConnectedAgent) =>
    evals.filter(({ path }) => servesEval(agent.paths, path)).length === 1

  return (
    <Popover.Root open={isOpen} onOpenChange={setOpen}>
      <Popover.Trigger
        className={cn(
          "cursor-pointer outline-ring focus-visible:outline-2",
          className
        )}
        {...props}
      />
      <Popover.Portal>
        <Popover.Positioner
          side={side}
          sideOffset={side === "top" ? 16 : 8}
          align={align}
          className="z-50"
        >
          <Popover.Popup
            aria-label="Connected agents"
            className="flex max-h-(--available-height) w-95 max-w-(--available-width) flex-col divide-y divide-line overflow-y-auto rounded-xl border border-line bg-raised text-sm text-text shadow-lg outline-none"
          >
            {agents.map((agent) => (
              <AgentSection
                key={agent.id}
                agent={agent}
                here={here}
                servesOneEval={servesOneEval(agent)}
                onFollow={() => setOpen(false)}
              />
            ))}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  )
}

function agentStatus(agent: ConnectedAgent, { evalName, now }: Here): string {
  const last = agent.calls?.at(-1)
  if (!last) return connectedFor(agent.started_at, now)
  if (!isDoing(agent, now)) return `last action ${formatAgo(last.at, now)}`
  const doing = callSentence(last, "present")
  const other = otherEval(last.about.eval_name, evalName)
  return other ? `${other} · ${doing}` : doing
}

/** The server lists the agent that acted last first. */
function lastActionOf([first]: readonly ConnectedAgent[], now: number): string {
  const last = first.calls?.at(-1)
  if (!last) return "no actions yet"
  const ago = formatAgo(last.at, now)
  return `last action ${ago === "now" ? "just now" : ago}`
}

/** The eval of a call, when it is not the one on the screen. */
const otherEval = (named: string | undefined, open: string | null) =>
  named === open ? undefined : named

/** One agent: who it is, how long it has been connected, and its latest actions. */
export function AgentSection({
  agent,
  here,
  servesOneEval,
  onFollow,
}: {
  agent: ConnectedAgent
  here: Here
  servesOneEval: boolean
  onFollow: () => void
}) {
  const [isAll, setAll] = useState(false)
  const lines = foldCalls(agent.calls ?? [])
  const earlier = lines.length - LINES_SHOWN
  const isWorking = isDoing(agent, here.now)

  return (
    <section className="shrink-0">
      <header className="flex items-center gap-3 border-b border-line px-4 py-3">
        <AgentFace client={agent.client} isWorking={isWorking} />
        <div className="min-w-0">
          <h2 className="font-medium wrap-anywhere">
            {agentNames(`${agent.client} ${agent.client_version}`).full}
          </h2>
          <p className="text-xs text-muted">
            {connectedFor(agent.started_at, here.now)}
          </p>
        </div>
      </header>
      {here.evalName !== null && (
        <HeldRequests agentId={agent.id} onFollow={onFollow} />
      )}
      {lines.length === 0 ? (
        <p className="px-4 py-3 text-muted">No actions yet</p>
      ) : (
        <ol className="py-2">
          {(isAll ? lines : lines.slice(0, LINES_SHOWN)).map((line, index) => (
            <ActionLine
              key={`${line.call.at} ${index}`}
              line={line}
              here={here}
              isNow={index === 0 && isWorking}
              servesOneEval={servesOneEval}
              onFollow={onFollow}
            />
          ))}
        </ol>
      )}
      {earlier > 0 && (
        <button
          type="button"
          aria-expanded={isAll}
          onClick={() => setAll(!isAll)}
          className="mx-4 mb-3 cursor-pointer rounded-sm text-xs text-muted outline-ring hover:text-text focus-visible:outline-2"
        >
          {isAll
            ? "Show fewer"
            : `Show ${earlier} earlier ${earlier === 1 ? "action" : "actions"}`}
        </button>
      )}
    </section>
  )
}

/** The open eval's requests that this agent has taken and not yet answered, as links. */
function HeldRequests({
  agentId,
  onFollow,
}: {
  agentId: string
  onFollow: () => void
}) {
  const { data } = useLiveApi(() => fetchRequests(), [], "proposals")
  const held = (data?.requests ?? []).filter(
    ({ state, agent_id }) => state === "taken" && agent_id === agentId
  )
  if (held.length === 0) return null
  return (
    <ul className="flex flex-col gap-1 border-b border-line px-4 py-2.5">
      {held.map(({ id, text }) => (
        <li key={id} className="flex gap-2">
          <span className="shrink-0 text-muted">Has your request</span>
          <Link
            to={requestPath(id)}
            onClick={onFollow}
            className="min-w-0 truncate rounded-sm underline outline-ring hover:text-accent focus-visible:outline-2"
          >
            {titleAndRest(text).title}
          </Link>
        </li>
      ))}
    </ul>
  )
}

function ActionLine({
  line: { call, times },
  here: { evalName, now },
  isNow,
  servesOneEval,
  onFollow,
}: {
  line: FoldedCall
  here: Here
  isNow: boolean
  servesOneEval: boolean
  onFollow: () => void
}) {
  const { lead, subject } = callWords(call, isNow ? "present" : "past")
  const named = call.about.eval_name
  const isOfOpenEval =
    evalName !== null && (named ? named === evalName : servesOneEval)
  const target = isOfOpenEval ? callTarget(call) : null
  const other = otherEval(named, evalName)
  const verb = lead.charAt(0).toUpperCase() + lead.slice(1)

  return (
    <li className="flex items-baseline gap-3 px-4 py-1.5">
      <span className="min-w-0 wrap-anywhere">
        {other && <span className="text-muted">{other} · </span>}
        {verb}{" "}
        {target ? (
          <Link
            to={target}
            onClick={onFollow}
            className="rounded-sm underline outline-ring focus-visible:outline-2"
          >
            {subject}
          </Link>
        ) : (
          subject
        )}
        {times > 1 && <span className="text-muted"> · {times} times</span>}
      </span>
      <span className="ml-auto shrink-0 text-xs text-muted">
        {formatAgo(call.at, now).replace(" ago", "")}
      </span>
    </li>
  )
}
