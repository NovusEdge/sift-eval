import type { Draft } from "@/composer/drafts"
import { keptState } from "@/composer/kept"
import {
  ApiError,
  answerProposal,
  commentOnProposal,
  fetchProposal,
  type PagePick,
  type Proposal,
} from "@/lib/api"

import {
  type Answer,
  type Failure,
  holdsAnswer,
  sendFailure,
  type SentAnswer,
  sentAnswer,
} from "./answering"

/** An answer with the draft it came from, which is emptied once the server has it. */
export type Message = {
  answer: Answer
  draft: Draft
  picks: PagePick[]
  /** Makes known runs of the examples. With "accept" only. */
  keepsExamples?: boolean
}

/** Of each proposal. The person can leave its page before the server answers. */
const sends = keptState<{
  isSending: boolean
  failure: (Failure & { sent: SentAnswer; draft: Draft }) | null
}>({ isSending: false, failure: null })

/** Sends one answer at a time, and hands the proposal the server then has to `apply`. */
export function useSend({
  name,
  proposal,
  apply,
}: {
  /** Tells the proposal from those of every eval. */
  name: string
  proposal: Proposal
  apply: (proposal: Proposal) => void
}) {
  const { id } = proposal
  const { isSending, failure } = sends.use(name)

  /** True once the server took it. */
  async function send(
    digest: string,
    { answer, draft, picks, keepsExamples }: Message
  ) {
    // A second click can come before the render that disables the buttons.
    if (sends.read(name).isSending) return false
    sends.change(name, { isSending: true, failure: null })
    const { text } = draft
    const sent = sentAnswer(proposal, answer, text)
    // The other answers are news to the agent that proposed it, and take no address.
    const isToOne = answer === "comment" || answer === "send-back"
    const body = { text, picks, to: (isToOne && draft.to) || undefined }
    try {
      apply(
        await (answer === "comment"
          ? commentOnProposal(id, body)
          : answerProposal(id, answer, {
              digest,
              ...body,
              keep_examples: keepsExamples,
            }))
      )
      return true
    } catch (error) {
      // A conflict says the page is behind, and a failure that is no refusal can follow the
      // write. The revision on the screen stays. A failed second read is left to the live one.
      const isRefused =
        error instanceof ApiError &&
        error.status < 500 &&
        error.code !== "proposal_conflict"
      const fresh = isRefused
        ? undefined
        : await fetchProposal(id).catch(() => undefined)
      if (fresh) apply(fresh)
      sends.change(name, {
        failure: {
          ...sendFailure(error, { sentDigest: digest, fresh }),
          sent,
          draft,
        },
      })
      return false
    } finally {
      sends.change(name, { isSending: false })
    }
  }

  // The thread can come to hold the answer later, from the live read.
  const savedDraft =
    failure && holdsAnswer(proposal, failure.sent) ? failure.draft : null

  return {
    send,
    isSending,
    failure: savedDraft === null ? failure : null,
    /** That of an answer that seemed to fail and that the server has after all. */
    savedDraft,
    clearFailure: () => sends.change(name, { failure: null }),
  }
}
