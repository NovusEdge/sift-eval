import { formatAgo } from "@/components/sift/format"
import type {
  AgentRequest,
  ConnectedAgent,
  ProposalEntry,
  ProposalState,
} from "@/lib/api"
import { agentNames } from "@/lib/data/agentName"

import { hasLostItsAgent } from "./requestList"

export const STATE_LABELS: Record<ProposalState, string> = {
  open: "waiting for you",
  sent_back: "sent back",
  accepted: "accepted",
  rejected: "rejected",
  withdrawn: "withdrawn",
}

export const isClosed = (state: ProposalState) =>
  state === "accepted" || state === "rejected" || state === "withdrawn"

/** `at` is when it came to its column. */
export type BoardCard = { id: string; at: string } & (
  | { kind: "proposal"; entry: ProposalEntry }
  | { kind: "request"; request: AgentRequest }
)

/**
 * The cards of each step, newest first. An answered request is its proposal's card, and one
 * whose agent has gone waits with those that no agent has taken yet. `agents` are those
 * that serve the eval now.
 */
export function boardColumns(
  entries: readonly ProposalEntry[],
  requests: readonly AgentRequest[],
  agents: readonly Pick<ConnectedAgent, "id" | "client">[]
) {
  const cards: BoardCard[] = [
    ...entries.map((entry) => ({
      kind: "proposal" as const,
      id: entry.id,
      at: entry.updated_at,
      entry,
    })),
    ...requests.map((request) => ({
      kind: "request" as const,
      id: request.id,
      at: request.ended_at ?? request.delivered_at ?? request.created_at,
      request,
    })),
  ].sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
  const stepOf = (card: BoardCard) => {
    if (card.kind === "proposal") return card.entry.state
    return hasLostItsAgent(card.request, agents) ? "asked" : card.request.state
  }
  const inState = (...states: (ProposalState | AgentRequest["state"])[]) =>
    cards.filter((card) => states.includes(stepOf(card)))
  return {
    asked: inState("asked"),
    withAgent: inState("taken", "sent_back"),
    waiting: inState("open"),
    closed: inState("accepted", "rejected", "withdrawn", "declined"),
  }
}

export type ListEffect = { title: string; basis?: string }

export function listEffect(entry: ProposalEntry): ListEffect {
  if (!isClosed(entry.state)) return measuredEffect(entry)
  const label = STATE_LABELS[entry.state]
  return {
    title: label[0].toUpperCase() + label.slice(1),
    basis: closedBasis(entry),
  }
}

function measuredEffect(entry: ProposalEntry): ListEffect {
  const { verdict_changes: changes, compared, new_task: added } = entry
  if (added) return { title: "A new task", basis: added }
  if (changes === null) return { title: "Effect not known" }
  const trials = `${compared} trials compared`
  if (compared === 0)
    return { title: "Effect not known", basis: "with no trials compared" }
  if (changes === 0)
    return { title: "No verdict changes", basis: `in ${trials}` }
  return { title: movedWords(entry), basis: `of ${trials}` }
}

function movedWords({
  verdict_changes,
  pass_to_fail,
  fail_to_pass,
}: ProposalEntry): string {
  const moves = [
    pass_to_fail > 0 && `${pass_to_fail} pass to fail`,
    fail_to_pass > 0 && `${fail_to_pass} fail to pass`,
  ].filter(Boolean)
  return moves.join(", ") || `${verdict_changes} verdict changes`
}

/** The entry's numbers are the preview's: whether a regrade ran, the list does not know. */
function closedBasis({
  state,
  pass_to_fail: failed,
}: ProposalEntry): string | undefined {
  if (failed === 0) return undefined
  if (state === "accepted") return `preview: ${failed} pass to fail`
  return `${failed} ${failed === 1 ? "pass" : "passes"} would have failed`
}

export function cardMeta(entry: ProposalEntry, now: number): string {
  const age = formatAgo(entry.updated_at, now)
  const when = entry.state === "sent_back" ? `sent back ${age}` : age
  const showsRevision = !isClosed(entry.state) || entry.revisions > 1
  return showsRevision ? `${when} · revision ${entry.revisions}` : when
}

/** What was written with the answer that gave the proposal its state, and by whom. */
export function cardNote(entry: ProposalEntry): string | undefined {
  if (!entry.answer_text) return undefined
  const author =
    entry.state === "withdrawn" ? agentNames(entry.agent).program : "You"
  return `${author}: “${entry.answer_text}”`
}
