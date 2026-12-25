import {
  ApiError,
  type Proposal,
  type ProposalAnswer,
  type RegradeScope,
} from "@/lib/api"
import { agentNames } from "@/lib/data/agentName"

import { isClosed, STATE_LABELS } from "./proposalList"

export type Answer = ProposalAnswer | "comment"

type AnswerState = {
  state: Proposal["state"]
  outdated: readonly string[]
  /** The number of a revision that came after the one on the screen. */
  newer: number | null
  isSending: boolean
}

/** Why this answer cannot be sent now, in words for the person, or null. */
export function answerBlock(
  answer: Answer,
  { state, outdated, newer, isSending }: AnswerState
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
  return null
}

export function newerRevision(
  { revisions }: Pick<Proposal, "revisions">,
  readDigest: string
): number | null {
  return revisions.at(-1)?.digest === readDigest ? null : revisions.length
}

export type Failure = { title: string; text: string; tone: "warn" | "error" }

const NOT_SAVED = "Your answer was not saved"

const REMOTE_WRITES_OFF =
  "sift serve accepts no changes at this address. Open sift on the machine that runs it, or start it with --allow-remote-writes."

/** `fresh` is the proposal as read again after the refusal. */
export function sendFailure(
  error: unknown,
  { sentDigest, fresh }: { sentDigest: string; fresh?: Proposal }
): Failure {
  const code = error instanceof ApiError ? error.code : null
  const message = error instanceof Error ? error.message : String(error)
  const newer = fresh ? newerRevision(fresh, sentDigest) : null
  if (code === "proposal_conflict" && fresh && newer !== null) {
    const { program } = agentNames(fresh.agent)
    return {
      title: `Not sent: ${program} sent revision ${newer}`,
      text: `The page shows revision ${newer} now. What you typed is still in the box.`,
      tone: "warn",
    }
  }
  const text = code === "remote_writes_off" ? REMOTE_WRITES_OFF : message
  return { title: NOT_SAVED, text, tone: "error" }
}

export function needsConfirmation(scope: RegradeScope | null): boolean {
  if (!scope) return false
  return scope.commands.length > 0 || scope.judge_checks.length > 0
}
