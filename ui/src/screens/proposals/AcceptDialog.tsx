import { Dialog } from "@base-ui/react/dialog"

import { Button } from "@/components/ui/button"
import type { ProposalRevision, RegradeScope } from "@/lib/api"

import { Notice } from "./effect/Notice"
import { addedLines, gradedAgain, wrongSigns } from "./regrade"
import { ScopeTable } from "./ScopeTable"

export function AcceptDialog({
  isOpen,
  revision,
  scope,
  startedBy,
  isSending,
  blocked,
  onCancel,
  onAccept,
}: {
  isOpen: boolean
  revision: ProposalRevision
  scope: RegradeScope | null
  startedBy: string
  isSending: boolean
  /** Why it can no longer be accepted, such as a revision that came while it was open. */
  blocked: string | null
  onCancel: () => void
  onAccept: () => void
}) {
  const signs = wrongSigns(revision)
  return (
    <Dialog.Root
      open={isOpen}
      onOpenChange={(open) => !open && !isSending && onCancel()}
    >
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-scrim" />
        <Dialog.Popup className="fixed inset-0 z-50 m-auto flex h-fit max-h-[calc(100%-32px)] w-[600px] max-w-[calc(100%-32px)] flex-col gap-4 overflow-y-auto rounded-2xl border border-line bg-surface p-6 text-sm text-text outline-none">
          <Dialog.Title className="text-xl font-medium">
            Accept this change?
          </Dialog.Title>
          <Dialog.Description className="leading-relaxed wrap-anywhere text-muted">
            {addedLines(revision.files)} Your saved grades stay as they are
            until the regrade below runs.
          </Dialog.Description>
          {scope ? (
            <ScopeTable
              trialsLabel="Trials graded again"
              trials={gradedAgain(scope.trials)}
              scope={scope}
              startedBy={startedBy}
            />
          ) : (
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
          {blocked && blocked !== "Sending" && <p role="alert">{blocked}</p>}
          <div className="flex justify-end gap-2">
            <Dialog.Close
              render={<Button variant="outline" size="lg" />}
              disabled={isSending}
            >
              Cancel
            </Dialog.Close>
            <Button size="lg" disabled={blocked !== null} onClick={onAccept}>
              Accept
            </Button>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
