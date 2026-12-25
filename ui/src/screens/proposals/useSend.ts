import { useRef, useState } from "react"

import {
  ApiError,
  answerProposal,
  commentOnProposal,
  fetchProposal,
  type Proposal,
} from "@/lib/api"

import { type Answer, type Failure, sendFailure } from "./answering"

/** Sends one answer at a time, and hands the proposal the server then has to `apply`. */
export function useSend({
  id,
  apply,
  onNewRevision,
}: {
  id: string
  apply: (proposal: Proposal) => void
  /** A conflict found a revision that the answer was not about: show it. */
  onNewRevision: (proposal: Proposal) => void
}) {
  const [isSending, setSending] = useState(false)
  const [failure, setFailure] = useState<(Failure & { of: Answer }) | null>(
    null
  )
  // A second click can come before the render that disables the buttons.
  const isBusy = useRef(false)

  /** True once the server took it. */
  async function send(answer: Answer, digest: string, text: string) {
    if (isBusy.current) return false
    isBusy.current = true
    setSending(true)
    setFailure(null)
    try {
      apply(
        await (answer === "comment"
          ? commentOnProposal(id, text)
          : answerProposal(id, answer, { digest, text }))
      )
      return true
    } catch (error) {
      // Only a conflict says the page is behind. Any other failure must not change the text
      // under the person. A failed second read is left to the live one.
      const isConflict =
        error instanceof ApiError && error.code === "proposal_conflict"
      const fresh = isConflict
        ? await fetchProposal(id).catch(() => undefined)
        : undefined
      if (fresh) {
        apply(fresh)
        onNewRevision(fresh)
      }
      setFailure({
        ...sendFailure(error, { sentDigest: digest, fresh }),
        of: answer,
      })
      return false
    } finally {
      isBusy.current = false
      setSending(false)
    }
  }

  return { send, isSending, failure }
}
