import { Popover } from "@base-ui/react/popover"
import { useState } from "react"

import { Moon } from "@/components/fabricui/moon"
import { formatAgo } from "@/components/sift/format"
import type { ConnectedAgent } from "@/lib/api"
import {
  callSentence,
  callTarget,
  callWords,
  connectedFor,
  foldCalls,
  type FoldedCall,
  servesEval,
} from "@/lib/data/agentCalls"
import { agentNames, programName } from "@/lib/data/agentName"
import { evalIn, Link, usePathname } from "@/lib/route"
import { useSettings } from "@/lib/settings"
import { useNow } from "@/lib/useNow"

import { useAgentsData } from "./connectedAgents"

/** An agent is doing its last action for this long. */
const WORKING_MS = 60_000
const LINES_SHOWN = 6

/** What the lines and links of a call need to know about the screen. */
type Here = {
  /** Null on the home. */
  evalName: string | null
  now: number
}

/** The agents that serve the open eval, or every agent on the home. Nothing without one. */
export function AgentLine({ isCompact }: { isCompact: boolean }) {
  const { agents, evals } = useAgentsData()
  const evalName = evalIn(usePathname())
  const now = useNow(5_000)
  const [isOpen, setOpen] = useState(false)

  const folder = evals.find(({ name }) => name === evalName)?.path
  let shown = agents
  if (evalName !== null) {
    shown = folder
      ? agents.filter(({ paths }) => servesEval(paths, folder))
      : []
  }
  if (shown.length === 0) return null

  const here = { evalName, now }
  const [first] = shown
  const isAlone = shown.length === 1
  const name = isAlone ? programName(first.client) : `${shown.length} agents`
  const status = isAlone ? agentStatus(first, here) : lastActionOf(shown, now)
  const isWorking = shown.some((agent) => isDoing(agent, now))
  // One with a single eval needs no `eval_name` in a call to say which it means.
  const servesOneEval = (agent: ConnectedAgent) =>
    evals.filter(({ path }) => servesEval(agent.paths, path)).length === 1

  return (
    <Popover.Root open={isOpen} onOpenChange={setOpen}>
      <Popover.Trigger className="flex max-w-full min-w-0 cursor-pointer items-center h-8 gap-2.5 rounded-sm border border-line bg-raised px-2.5 text-sm outline-ring focus-visible:outline-2">
        <AgentMoon isWorking={isWorking} />
        <span className="font-medium whitespace-nowrap">{name}</span>
        {!isCompact && (
          <span className="min-w-0 truncate text-xs text-muted">{status}</span>
        )}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={8} align="end" className="z-50">
          <Popover.Popup
            aria-label="Connected agents"
            className="flex max-h-(--available-height) w-95 max-w-(--available-width) flex-col divide-y divide-line overflow-y-auto rounded-sm border border-line bg-raised text-sm text-text shadow-lg outline-none"
          >
            {shown.map((agent) => (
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

function isDoing({ calls = [] }: ConnectedAgent, now: number): boolean {
  const last = calls.at(-1)
  return last !== undefined && now - Date.parse(last.at) < WORKING_MS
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

function AgentMoon({ isWorking }: { isWorking: boolean }) {
  const { settings } = useSettings()
  return (
    <span aria-hidden className="flex shrink-0">
      {/* It caches its colours, so a change of mode needs a new one. */}
      <Moon
        key={settings.mode}
        size={20}
        state={isWorking ? "thinking" : "idle"}
      />
    </span>
  )
}

function AgentSection({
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
        <AgentMoon isWorking={isWorking} />
        <div className="min-w-0">
          <h2 className="font-medium wrap-anywhere">
            {agentNames(`${agent.client} ${agent.client_version}`).full}
          </h2>
          <p className="text-xs text-muted">
            {connectedFor(agent.started_at, here.now)}
          </p>
        </div>
      </header>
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
