import { formatAgo } from "@/components/sift/format"
import type { PagePick, Proposal, ProposalRevision } from "@/lib/api"
import { agentNames } from "@/lib/data/agentName"

import { isClosed, STATE_LABELS } from "./proposalList"

type ThreadEntry = Proposal["thread"][number]
type ThreadEvent = ThreadEntry["event"]

const EVENT_WORDS: Record<ThreadEvent, string> = {
  asked: "asked for a change",
  comment: "commented",
  sent_back: "sent it back",
  try_allowed: "allowed the try",
  accepted: "accepted it",
  rejected: "rejected it",
  withdrawn: "withdrew it",
}

export type ShownEntry = {
  at: string
  /** Null for the person. */
  agent: string | null
  what: string
  text: string
  picks: PagePick[]
  /** Set where the person said something that can be dealt with. */
  comment: ShownComment | null
}

export type ShownComment = {
  /** What the server calls it by: its place in the thread, counted from 1. */
  number: number
  /** Null while it is open. */
  resolution: { agent: string | null; what: string; note: string } | null
}

/** As `is_comment` in proposals.py has it. */
const isComment = ({ author, event, text, picks }: ThreadEntry) =>
  author === "person" &&
  (event === "comment" || event === "sent_back") &&
  (text !== "" || picks.length > 0)

/** Whether an agent still has to be given it, as `awaits_delivery` in proposals.py has it. */
export const awaitsAgent = (entry: ThreadEntry) =>
  entry.author === "person" &&
  !entry.delivered_at &&
  (!entry.resolved || (entry.event === "sent_back" && !entry.reopened_at))

/** What the person wrote in each comment that is not resolved, or the names of its picks. */
export const openComments = ({ thread }: Pick<Proposal, "thread">): string[] =>
  thread
    .filter((entry) => isComment(entry) && !entry.resolved)
    .map(
      ({ text, picks }) => text || picks.map(({ title }) => title).join(", ")
    )

function shownComment(
  entry: ThreadEntry,
  number: number,
  now: number
): ShownComment | null {
  if (!isComment(entry)) return null
  const { resolved } = entry
  if (!resolved) return { number, resolution: null }
  const { agent, at, revision, note } = resolved
  const what = revision
    ? `resolved it in revision ${revision}`
    : `resolved it · ${formatAgo(at, now)}`
  return { number, resolution: { agent, what, note } }
}

/** The thread with each revision's arrival in it, which the server keeps apart. */
export function threadEntries(
  { revisions, thread }: Pick<Proposal, "revisions" | "thread">,
  now: number
): ShownEntry[] {
  const sent = revisions.map((revision, index) => ({
    at: revision.created_at,
    agent: revision.agent,
    what: `sent revision ${index + 1} · ${formatAgo(revision.created_at, now)}`,
    text: "",
    picks: [],
    comment: null,
  }))
  const said = thread.map((entry, index) => {
    const words = [EVENT_WORDS[entry.event], formatAgo(entry.at, now)]
    if (entry.reopened_at && !entry.resolved) words.push("you reopened it")
    if (awaitsAgent(entry)) words.push("the agent gets it with its next call")
    return {
      at: entry.at,
      agent: entry.author === "person" ? null : (entry.agent ?? ""),
      what: words.join(" · "),
      text: entry.text,
      picks: entry.picks,
      comment: shownComment(entry, index + 1, now),
    }
  })
  return [...sent, ...said].sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
}

/** "Claude Code 2.1.355 · revision 2, sent 4 min ago", `shown` counted from 1. */
export function headerMeta(
  proposal: Proposal,
  shown: number,
  now: number
): string {
  const { state, thread, revisions } = proposal
  const revision = revisions[shown - 1]
  const answer =
    isClosed(state) || state === "sent_back"
      ? thread.findLast((entry) => entry.event === state)
      : undefined
  const verb = answer ? STATE_LABELS[state] : "sent"
  const at = answer?.at ?? revision.created_at
  return `${agentNames(revision.agent).full} · revision ${shown}, ${verb} ${formatAgo(at, now)}`
}

export type TrialRef = { task: string; config_slug: string; trial_id: string }

export function namedTrials(revision: ProposalRevision): TrialRef[] {
  const { examples, evidence, preview } = revision
  return [...examples, ...evidence.picks, ...preview.changes]
}

/** The reason cut at each id of a trial that the revision names, to link them. */
export function reasonParts(
  reason: string,
  trials: readonly TrialRef[]
): { text: string; trial?: TrialRef }[] {
  const byId = new Map(trials.map((trial) => [trial.trial_id, trial]))
  const parts: { text: string; trial?: TrialRef }[] = []
  let plain = ""
  // A trial id is a UTC time and six hex digits.
  for (const piece of reason.split(/(\d{8}T\d{6}Z-[0-9a-f]{6})/)) {
    const trial = byId.get(piece)
    if (!trial) {
      plain += piece
      continue
    }
    if (plain) parts.push({ text: plain })
    parts.push({ text: piece, trial })
    plain = ""
  }
  if (plain) parts.push({ text: plain })
  return parts
}
