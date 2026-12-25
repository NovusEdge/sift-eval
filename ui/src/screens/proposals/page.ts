import { formatAgo } from "@/components/sift/format"
import type { PagePick, Proposal, ProposalRevision } from "@/lib/api"
import { agentNames } from "@/lib/data/agentName"

import { isClosed, STATE_LABELS } from "./proposalList"

type ThreadEvent = Proposal["thread"][number]["event"]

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
  who: string
  what: string
  text: string
  picks: PagePick[]
}

/** The thread with each revision's arrival in it, which the server keeps apart. */
export function threadEntries(
  { revisions, thread }: Pick<Proposal, "revisions" | "thread">,
  now: number
): ShownEntry[] {
  const sent = revisions.map((revision, index) => ({
    at: revision.created_at,
    who: agentNames(revision.agent).program,
    what: `sent revision ${index + 1} · ${formatAgo(revision.created_at, now)}`,
    text: "",
    picks: [],
  }))
  const said = thread.map((entry) => {
    const isPerson = entry.author === "person"
    const delivery = entry.delivered_at
      ? "received by the agent"
      : "the agent gets it with its next call"
    const words = [EVENT_WORDS[entry.event], formatAgo(entry.at, now)]
    if (isPerson) words.push(delivery)
    return {
      at: entry.at,
      who: isPerson ? "You" : agentNames(entry.agent ?? "").program || "Agent",
      what: words.join(" · "),
      text: entry.text,
      picks: entry.picks,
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
