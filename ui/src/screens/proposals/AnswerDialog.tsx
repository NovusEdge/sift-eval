import { Dialog } from "@base-ui/react/dialog"
import type { ReactNode } from "react"

import { Button } from "@/components/ui/button"

import { Notice } from "./effect/Notice"
import { counted } from "./effect/outcomes"

const COMMENTS_SHOWN = 3

/** Asks before an answer that closes the proposal. */
export function AnswerDialog({
  isOpen,
  title,
  description,
  confirm,
  isReady = true,
  isSending,
  blocked,
  openComments,
  onCancel,
  onConfirm,
  children,
}: {
  isOpen: boolean
  title: string
  /** What happens at once. */
  description: ReactNode
  /** The button that gives the answer. */
  confirm: string
  /** False while something among the children has to be ticked first. */
  isReady?: boolean
  isSending: boolean
  /** Why it can no longer be given, such as a revision that came while this was open. */
  blocked: string | null
  /** What they say. The answer leaves them open. */
  openComments: readonly string[]
  onCancel: () => void
  onConfirm: () => void
  /** What to look at before. */
  children?: ReactNode
}) {
  return (
    <Dialog.Root
      open={isOpen}
      onOpenChange={(open) => !open && !isSending && onCancel()}
    >
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-scrim" />
        <Dialog.Popup className="fixed inset-0 z-50 m-auto flex h-fit max-h-[calc(100%-32px)] w-[600px] max-w-[calc(100%-32px)] flex-col gap-4 overflow-y-auto rounded-2xl border border-line bg-surface p-6 text-sm text-text outline-none">
          <Dialog.Title className="text-xl font-medium">{title}</Dialog.Title>
          <Dialog.Description className="leading-relaxed wrap-anywhere text-muted">
            {description}
          </Dialog.Description>
          {children}
          {openComments.length > 0 && (
            <Notice
              tone="warn"
              title={`${counted(openComments.length, "comment")} ${
                openComments.length === 1 ? "is" : "are"
              } still open`}
            >
              {openComments.slice(0, COMMENTS_SHOWN).map((text, index) => (
                <p key={index} className="line-clamp-2">
                  “{text}”
                </p>
              ))}
              {openComments.length > COMMENTS_SHOWN && (
                <p>and {openComments.length - COMMENTS_SHOWN} more</p>
              )}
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
            <Button
              size="lg"
              disabled={blocked !== null || !isReady}
              onClick={onConfirm}
            >
              {confirm}
            </Button>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
