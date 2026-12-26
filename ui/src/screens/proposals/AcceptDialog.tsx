import { type ComponentProps, useState } from "react"

import { Checkbox } from "@/components/ui/checkbox"
import type { ProposalRevision, RegradeScope } from "@/lib/api"

import { AnswerDialog } from "./AnswerDialog"
import { BrokenRuns } from "./effect/KnownRuns"
import { knownGroups, knownRunName, trialsToKeep } from "./effect/knownGroups"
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
  onConfirm,
  ...asking
}: Omit<Asking, "onConfirm"> & {
  onConfirm: (keepsExamples: boolean) => void
  revision: ProposalRevision
  scope: RegradeScope | null
  /** Says who gets what the person wrote. Empty without a text. */
  delivery: string
  startedBy: string
}) {
  const signs = wrongSigns(revision)
  const hasRegrade = scope?.trials !== 0
  const { broken } = knownGroups(revision.known)
  // The runs by name, because a try that ends while this is open can add one.
  const breaks = broken.map(knownRunName).join(" ")
  const [agreedTo, setAgreedTo] = useState("")
  if (!asking.isOpen && agreedTo) setAgreedTo("")
  const keepable = trialsToKeep(revision.examples)
  const isNewTask = revision.new_task !== null
  const [keeps, setKeeps] = useState(true)
  if (!asking.isOpen && !keeps) setKeeps(true)
  return (
    <AnswerDialog
      {...asking}
      onConfirm={() => onConfirm(keeps && (keepable > 0 || isNewTask))}
      isReady={agreedTo === breaks}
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
      {broken.length > 0 && (
        <BrokenRuns runs={broken}>
          <label className="mt-3.5 flex cursor-pointer items-center gap-2.5 border-t border-line pt-3.5 font-medium">
            <Checkbox
              checked={agreedTo === breaks}
              onCheckedChange={(isChecked) =>
                setAgreedTo(isChecked ? breaks : "")
              }
            />
            {broken.length === 1
              ? "Accept it although it breaks this run"
              : `Accept it although it breaks these ${broken.length} runs`}
          </label>
        </BrokenRuns>
      )}
      {(keepable > 0 || isNewTask) && (
        <label className="flex cursor-pointer items-start gap-2.5 leading-normal">
          <Checkbox
            className="mt-0.5"
            checked={keeps}
            onCheckedChange={(isChecked) => setKeeps(isChecked === true)}
          />
          <span>
            <span className="font-medium">
              {isNewTask
                ? "Keep the reference patch as a known run that has to pass"
                : keepable === 1
                  ? "Keep the example it gets right as a known run"
                  : `Keep the ${keepable} examples it gets right as known runs`}
            </span>
            <span className="block text-muted">
              A later change that turns{" "}
              {isNewTask ? "its answer" : "one of these answers"} around is then
              shown in red.
            </span>
          </span>
        </label>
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
      description={`${
        revision.new_task
          ? "No task is added"
          : `${paths.join(" and ")} ${
              paths.length === 1 ? "stays as it is" : "stay as they are"
            }`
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
