import type { ComponentProps } from "react"

import type { ProposalRevision, RegradeScope } from "@/lib/api"

import { AnswerDialog } from "./AnswerDialog"
import { Notice } from "./effect/Notice"
import { addedLines, gradedAgain, wrongSigns } from "./regrade"
import { ScopeTable } from "./ScopeTable"

type Asking = Pick<
  ComponentProps<typeof AnswerDialog>,
  "isOpen" | "isSending" | "blocked" | "openComments" | "onCancel" | "onConfirm"
>

export function AcceptDialog({
  revision,
  scope,
  delivery,
  startedBy,
  ...asking
}: Asking & {
  revision: ProposalRevision
  scope: RegradeScope | null
  /** Says who gets what the person wrote. Empty without a text. */
  delivery: string
  startedBy: string
}) {
  const signs = wrongSigns(revision)
  const hasRegrade = scope?.trials !== 0
  return (
    <AnswerDialog
      {...asking}
      title="Accept this change?"
      description={`${addedLines(revision.files)} ${
        hasRegrade
          ? "Your saved grades stay as they are until the regrade below runs."
          : "No saved trial has to be graded again."
      }${delivery}`}
      confirm="Accept"
    >
      {scope && hasRegrade && (
        <ScopeTable
          trialsLabel="Trials graded again"
          trials={gradedAgain(scope.trials)}
          scope={scope}
          startedBy={startedBy}
        />
      )}
      {!scope && (
        <Notice tone="warn" title="What grading would run is not known">
          <p>
            sift cannot tell what grading would run or call. Check the diff
            before you accept.
          </p>
        </Notice>
      )}
      {signs && (
        <Notice tone="warn" title={signs.title}>
          <p>{signs.text}</p>
        </Notice>
      )}
    </AnswerDialog>
  )
}

export function RejectDialog({
  revision,
  delivery,
  message,
  ...asking
}: Asking & {
  revision: ProposalRevision
  /** Says who gets the message. Empty without one. */
  delivery: string
  /** What the person wrote in the bar, which goes with the rejection. */
  message: string
}) {
  const paths = revision.files.map(({ path }) => path)
  return (
    <AnswerDialog
      {...asking}
      title="Reject this change?"
      description={`${paths.join(" and ")} ${
        paths.length === 1 ? "stays as it is" : "stay as they are"
      }, and the proposal closes for good.${delivery}`}
      confirm="Reject"
    >
      {message && (
        <blockquote className="max-h-48 overflow-y-auto rounded-xl bg-raised px-3.5 py-3 wrap-anywhere whitespace-pre-wrap">
          {message}
        </blockquote>
      )}
    </AnswerDialog>
  )
}
