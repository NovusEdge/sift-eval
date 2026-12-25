import { formatAgo } from "@/components/sift/format"
import type { ProposalEntry, ProposalState } from "@/lib/api"
import { agentNames } from "@/lib/data/agentName"

export const STATE_LABELS: Record<ProposalState, string> = {
  open: "waiting for you",
  sent_back: "sent back",
  accepted: "accepted",
  rejected: "rejected",
  withdrawn: "withdrawn",
}

export const isClosed = (state: ProposalState) =>
  state === "accepted" || state === "rejected" || state === "withdrawn"

export function groupProposals(entries: readonly ProposalEntry[]) {
  return {
    waiting: entries.filter(({ state }) => state === "open"),
    withAgent: entries.filter(({ state }) => state === "sent_back"),
    closed: entries
      .filter(({ state }) => isClosed(state))
      .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at)),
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
  const { verdict_changes: changes, compared } = entry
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
