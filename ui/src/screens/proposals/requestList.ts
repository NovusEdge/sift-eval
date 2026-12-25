import { formatAgo } from "@/components/sift/format"
import type { AgentRequest, ConnectedAgent } from "@/lib/api"
import { idleFor, quietWords, stuckWords } from "@/lib/data/agentCalls"
import { agentNames, programName } from "@/lib/data/agentName"
import { recipientOf, type StartedHere } from "@/shell/connectedAgents"

export const isOpenRequest = ({ state }: AgentRequest) =>
  state === "asked" || state === "taken"

export function requestMeta(request: AgentRequest, now: number): string {
  if (request.ended_at) return formatAgo(request.ended_at, now)
  return `asked ${formatAgo(request.created_at, now)}`
}

/** With its calls where they are known, which say whether it is idle. */
type Agent = Pick<ConnectedAgent, "id" | "client"> &
  Partial<Pick<ConnectedAgent, "calls" | "started_at">>

/**
 * Whether the session that took it has gone, which gives it to the next agent as an asked one
 * is given. Never true of one from an older sift, which does not say which session has it.
 */
export const hasLostItsAgent = (
  { state, agent_id }: AgentRequest,
  agents: readonly Agent[]
) =>
  state === "taken" && !!agent_id && !agents.some(({ id }) => id === agent_id)

export type RequestOutcome = {
  title?: string
  basis?: string
  /** The agent that has it repeats a call that changes nothing. */
  isStuck?: boolean
  /** The agent that gets it next and makes no calls, so that it waits until someone prompts it. */
  idleAgent?: string
}

/**
 * What came of a request, or keeps it from moving on. Null while an agent works on it.
 * `agents` are those that serve the eval now, and `started` is the one sift starts itself.
 */
export function requestOutcome(
  request: AgentRequest,
  agents: readonly Agent[],
  now: number,
  started: StartedHere | null = null
): RequestOutcome | null {
  switch (request.state) {
    case "asked": {
      const { words, idleAgent } = whoIsNext(request, agents, now, started)
      const lostBy = request.taken_back_from.at(-1)
      if (!lostBy) return { basis: words, idleAgent }
      const program = programName(lostBy.client)
      return {
        basis: `Taken back from ${program}, which kept repeating one call. ${words}`,
        idleAgent,
      }
    }
    case "taken": {
      const { program } = agentNames(request.agent ?? "")
      if (!request.agent_id) {
        return agents.length
          ? null
          : { basis: `${program} has it, and no agent is connected now` }
      }
      if (hasLostItsAgent(request, agents)) {
        const left = `${program} disconnected before it answered`
        if (agents.length === 0) {
          return {
            basis: started ? `${left}. ${withNobodyThere(started)}` : left,
          }
        }
        const { words, idleAgent } = whoIsNext(request, agents, now, started)
        return { basis: `${left}. ${words}`, idleAgent }
      }
      // sift keeps `stuck` on a request after its agent has gone, so it is read only here.
      const { stuck } = request
      if (stuck) return { basis: stuckWords(stuck, stuck.times), isStuck: true }
      const lastSeenAt =
        request.last_call_at ?? request.delivered_at ?? request.created_at
      const quiet = quietWords(lastSeenAt, now)
      return quiet ? { basis: quiet } : null
    }
    case "declined":
      return { title: "Closed by the agent", basis: `“${request.reason}”` }
    case "withdrawn":
      return { title: "Withdrawn" }
    case "answered":
      return { title: "Answered with a proposal" }
  }
}

/** Every request as a conversation reads: the oldest first. */
export const inOrderAsked = (requests: readonly AgentRequest[]) =>
  requests.toSorted((a, b) => a.created_at.localeCompare(b.created_at))

/** The open requests, the newest first. */
export const openRequests = (requests: readonly AgentRequest[]) =>
  requests
    .filter(isOpenRequest)
    .sort((a, b) => b.created_at.localeCompare(a.created_at))

/** Where an open request is, in a few words: who has it, or what keeps it waiting. */
export function openRequestStatus(
  request: AgentRequest,
  agents: readonly Agent[],
  now: number,
  started: StartedHere | null = null
): string {
  const waiting = requestOutcome(request, agents, now, started)?.basis
  return waiting ?? `With ${agentNames(request.agent ?? "").program}`
}

/** What happens to a message while no agent is connected. */
function withNobodyThere(started: StartedHere | null): string {
  if (!started) return "No agent is connected"
  // Names the program itself, and what it ended with.
  if (started.failure) return started.failure
  const program = programName(started.program)
  return started.isRunning
    ? `sift started ${program} for it`
    : `sift starts ${program} for it`
}

/** Who is given a request that no agent has, or why nobody is. */
function whoIsNext(
  { to, taken_back_from: lostBy }: AgentRequest,
  agents: readonly Agent[],
  now: number,
  started: StartedHere | null
): { words: string; idleAgent?: string } {
  if (agents.length === 0) return { words: withNobodyThere(started) }
  // sift does not give it again to one that it took it back from.
  const others = agents.filter(
    ({ id }) => !lostBy.some((session) => session.id === id)
  )
  if (others.length === 0) return { words: "No other agent is connected" }
  const next = recipientOf(others, to?.id ?? null)
  if (!next) return { words: "The first agent to call sift gets it" }
  const program = programName(next.client)
  const words = `${program} gets it with its next call`
  // sift cannot start that call: an idle agent makes one when its person prompts it.
  const idle = idleFor(next, now)
  return idle
    ? { words: `${words}, and has made none ${idle}`, idleAgent: program }
    : { words }
}
