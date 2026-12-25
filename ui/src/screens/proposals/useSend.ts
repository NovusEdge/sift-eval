import { useRef, useState } from "react"

import type { Draft } from "@/composer/drafts"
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
}

/** Sends one answer at a time, and hands the proposal the server then has to `apply`. */
export function useSend({
  proposal,
  apply,
}: {
  proposal: Proposal
  apply: (proposal: Proposal) => void
}) {
  const { id } = proposal
  const [isSending, setSending] = useState(false)
  const [failure, setFailure] = useState<
    (Failure & { sent: SentAnswer; draft: Draft }) | null
  >(null)
  // A second click can come before the render that disables the buttons.
  const isBusy = useRef(false)

  /** True once the server took it. */
  async function send(digest: string, { answer, draft, picks }: Message) {
    if (isBusy.current) return false
    isBusy.current = true
    setSending(true)
    setFailure(null)
    const { text } = draft
    const sent = sentAnswer(proposal, answer, text)
    try {
      apply(
        await (answer === "comment"
          ? commentOnProposal(id, { text, picks })
          : answerProposal(id, answer, { digest, text, picks }))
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
      setFailure({
        ...sendFailure(error, { sentDigest: digest, fresh }),
        sent,
        draft,
      })
      return false
    } finally {
      isBusy.current = false
      setSending(false)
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
    clearFailure: () => setFailure(null),
  }
}
