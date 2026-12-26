import { ApiError, type Proposal, type ProposalAnswer } from "@/lib/api"
import { agentNames } from "@/lib/data/agentName"

import { isClosed, STATE_LABELS } from "./proposalList"

export type Answer = ProposalAnswer | "comment"

type AnswerState = {
  state: Proposal["state"]
  outdated: readonly string[]
  /** What the server would refuse to accept it for. */
  notAcceptable: string | null
  /** The number of a revision that came after the one on the screen. */
  newer: number | null
  isSending: boolean
}

/** Why this answer cannot be sent now, in words for the person, or null. */
export function answerBlock(
  answer: Answer,
  { state, outdated, notAcceptable, newer, isSending }: AnswerState
): string | null {
  if (isSending) return "Sending"
  // A comment names no revision, so it can follow one that was not read.
  if (answer === "comment") return null
  if (isClosed(state)) return `This proposal is already ${STATE_LABELS[state]}`
  if (newer !== null) return `Show revision ${newer} first`
  // The server takes only a rejection of a proposal that was sent back.
  if (state === "sent_back" && answer !== "reject") {
    return "Waiting for a new revision"
  }
  if (answer === "accept" && outdated.length > 0) {
    return `${outdated.join(" and ")} changed after this was proposed`
  }
  return answer === "accept" ? notAcceptable : null
}

/** The buttons of the answer bar. The last is the main one. */
export function offeredAnswers(
  state: Proposal["state"],
  { isEmpty }: { isEmpty: boolean }
): Exclude<Answer, "try">[] {
  if (isEmpty) return ["reject", "accept"]
  // Only an open proposal can be sent back, and a comment reaches the agent the same way.
  if (state !== "open") return ["reject", "accept", "comment"]
  return ["reject", "accept", "comment", "send-back"]
}

export function newerRevision(
  { revisions }: Pick<Proposal, "revisions">,
  readDigest: string
): number | null {
  return revisions.at(-1)?.digest === readDigest ? null : revisions.length
}

export type Failure = { title: string; text: string; tone: "warn" | "error" }

const EVENTS = {
  comment: "comment",
  "send-back": "sent_back",
  try: "try_allowed",
  accept: "accepted",
  reject: "rejected",
} as const satisfies Record<Answer, Proposal["thread"][number]["event"]>

/** An answer, and how many like it the thread held before it was sent. */
export type SentAnswer = {
  answer: Answer
  text: string
  heldBefore: number
}

const held = (
  { thread }: Pick<Proposal, "thread">,
  answer: Answer,
  text: string
) =>
  thread.filter(
    (entry) =>
      entry.author === "person" &&
      entry.event === EVENTS[answer] &&
      // The server saves the text without the space around it.
      entry.text === text.trim()
  ).length

export const sentAnswer = (
  proposal: Pick<Proposal, "thread">,
  answer: Answer,
  text: string
): SentAnswer => ({ answer, text, heldBefore: held(proposal, answer, text) })

export const holdsAnswer = (
  proposal: Pick<Proposal, "thread">,
  { answer, text, heldBefore }: SentAnswer
) => held(proposal, answer, text) > heldBefore

/** By the server's code, where its own words do not say what to do. */
const REFUSALS: Partial<Record<string, string>> = {
  remote_writes_off:
    "sift serve accepts no changes at this address. Open sift on the machine that runs it, or start it with --allow-remote-writes.",
  body_too_large:
    "It is too large. One message holds about 64,000 characters or 400 picked trials. Shorten it, or take out something you picked.",
}

/** `fresh` is the proposal as read again after the refusal. */
export function sendFailure(
  error: unknown,
  { sentDigest, fresh }: { sentDigest: string; fresh?: Proposal }
): Failure {
  const code = error instanceof ApiError ? error.code : null
  const newer = fresh ? newerRevision(fresh, sentDigest) : null
  if (code === "proposal_conflict" && fresh && newer !== null) {
    const { program } = agentNames(fresh.agent)
    return {
      title: `Not sent: ${program} sent revision ${newer}`,
      text: `Show it and read it before you answer. What you typed is still in the bar.`,
      tone: "warn",
    }
  }
  return savingFailure(error, "answer")
}

/** For something the person sent that the server did not say it has. */
export function savingFailure(
  error: unknown,
  sent: "answer" | "request" | "change"
): Failure {
  const message = error instanceof Error ? error.message : String(error)
  // Only a 4xx is the server saying no. Anything else can follow the write.
  const isRefused =
    error instanceof ApiError && error.status >= 400 && error.status < 500
  if (!isRefused) {
    return {
      title: `It is not known whether your ${sent} was saved`,
      text: message,
      tone: "error",
    }
  }
  return {
    title: `Your ${sent} was not saved`,
    text: (error.code && REFUSALS[error.code]) ?? message,
    tone: "error",
  }
}
