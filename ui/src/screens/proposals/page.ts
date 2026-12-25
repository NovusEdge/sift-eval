import { formatAgo } from "@/components/sift/format"
import type {
  ConnectedAgent,
  PagePick,
  Proposal,
  ProposalRevision,
} from "@/lib/api"
import {
  lowerFirst,
  quietWords,
  repeatedCall,
  stuckWords,
} from "@/lib/data/agentCalls"
import { agentNames, programName } from "@/lib/data/agentName"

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
  /** Set while the agent that was given it repeats a call that changes nothing. */
  stuck: string | null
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

const NEXT_CALL = "the agent gets it with its next call"

type Agent = Pick<ConnectedAgent, "id" | "calls">

/**
 * Where a comment is that an agent was given and that nothing was written after: with that
 * agent, or what keeps the agent from it. As `_left_unanswered` in proposals.py has it, the
 * comment goes to the next agent once that one has gone.
 */
function givenComment(
  proposal: Pick<Proposal, "state" | "revisions" | "thread">,
  entry: ThreadEntry,
  agents: readonly Agent[] | null,
  now: number
): { words: string[]; stuck: string | null } {
  const nothing = { words: [], stuck: null }
  const { delivered_to: givenTo, delivered_at: givenAt } = entry
  const canBeHeld =
    !isClosed(proposal.state) && isComment(entry) && !entry.resolved
  if (!agents || !canBeHeld) return nothing
  const agentsSaid =
    proposal.revisions.length +
    proposal.thread.filter(({ author }) => author === "agent").length
  if (!givenTo || !givenAt || entry.agents_said_before !== agentsSaid) {
    return nothing
  }
  const program = programName(givenTo.client)
  const holder = agents.find(({ id }) => id === givenTo.id)
  if (!holder) {
    const left = `${program} disconnected before it answered`
    return { words: agents.length ? [left, NEXT_CALL] : [left], stuck: null }
  }
  const repeated = repeatedCall(holder)
  if (repeated) {
    return { words: [], stuck: stuckWords(repeated.call, repeated.times) }
  }
  const quiet = quietWords(holder.calls.at(-1)?.at ?? givenAt, now)
  return {
    words: [quiet ? lowerFirst(quiet) : `with ${program}`],
    stuck: null,
  }
}

/**
 * The thread with each revision's arrival in it, which the server keeps apart. `agents` are
 * those that serve the eval now, or null while that is not known.
 */
export function threadEntries(
  proposal: Pick<Proposal, "state" | "revisions" | "thread">,
  now: number,
  agents: readonly Agent[] | null = null
): ShownEntry[] {
  const { revisions, thread } = proposal
  const sent = revisions.map((revision, index) => ({
    at: revision.created_at,
    agent: revision.agent,
    what: `sent revision ${index + 1} · ${formatAgo(revision.created_at, now)}`,
    stuck: null,
    text: "",
    picks: [],
    comment: null,
  }))
  const said = thread.map((entry, index) => {
    const words = [EVENT_WORDS[entry.event], formatAgo(entry.at, now)]
    if (entry.reopened_at && !entry.resolved) words.push("you reopened it")
    if (awaitsAgent(entry)) words.push(NEXT_CALL)
    const given = givenComment(proposal, entry, agents, now)
    return {
      at: entry.at,
      agent: entry.author === "person" ? null : (entry.agent ?? ""),
      what: [...words, ...given.words].join(" · "),
      stuck: given.stuck,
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

export type TextPart = { text: string; trial?: TrialRef; isCode?: true }

/** What stood between two backticks on one line is a name or a command, as agents write them. */
function withCodeParts(text: string): TextPart[] {
  return text.split(/`([^`\n]+)`/).flatMap((piece, index): TextPart[] => {
    if (piece === "") return []
    return [index % 2 ? { text: piece, isCode: true } : { text: piece }]
  })
}

/**
 * An agent's text cut at each id of a trial it may name, to link them, and at each span
 * between backticks.
 */
export function reasonParts(
  reason: string,
  trials: readonly TrialRef[]
): TextPart[] {
  const byId = new Map(trials.map((trial) => [trial.trial_id, trial]))
  const parts: TextPart[] = []
  let plain = ""
  // A trial id is a UTC time and six hex digits. The backticks an agent puts round one go.
  for (const piece of reason.split(/`?(\d{8}T\d{6}Z-[0-9a-f]{6})`?/)) {
    const trial = byId.get(piece)
    if (!trial) {
      plain += piece
      continue
    }
    parts.push(...withCodeParts(plain), { text: piece, trial })
    plain = ""
  }
  return [...parts, ...withCodeParts(plain)]
}
