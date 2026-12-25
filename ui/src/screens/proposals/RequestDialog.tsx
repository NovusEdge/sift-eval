import { Dialog } from "@base-ui/react/dialog"
import { useState } from "react"

import { PickTags } from "@/components/sift/PickTags"
import { Button } from "@/components/ui/button"
import {
  type AgentRequest,
  type ConnectedAgent,
  withdrawRequest,
} from "@/lib/api"
import { Link, proposalPath } from "@/lib/route"
import { useNow } from "@/lib/useNow"

import { requestPrompt } from "./commands"
import { ContinueNotice } from "./ContinueNotice"
import { Notice } from "./effect/Notice"
import { isOpenRequest, requestMeta, requestOutcome } from "./requestList"

/** The whole of a request, which has no page of its own. */
export function RequestDialog({
  request,
  evalName,
  agents,
  onClose,
  onChanged,
}: {
  request: AgentRequest
  evalName: string
  /** Those that serve this eval now. */
  agents: readonly ConnectedAgent[]
  onClose: () => void
  onChanged: () => void
}) {
  const now = useNow()
  const [isSending, setSending] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const outcome = requestOutcome(request, agents)
  const isOpen = isOpenRequest(request)

  async function withdraw() {
    setSending(true)
    setFailure(null)
    try {
      await withdrawRequest(request.id)
      onClose()
    } catch (error) {
      setFailure(error instanceof Error ? error.message : String(error))
    } finally {
      setSending(false)
      // A refusal can mean that the agent answered it meanwhile.
      onChanged()
    }
  }

  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-scrim" />
        <Dialog.Popup className="fixed inset-0 z-50 m-auto flex h-fit max-h-[calc(100%-32px)] w-[560px] max-w-[calc(100%-32px)] flex-col gap-4 overflow-y-auto rounded-2xl border border-line bg-surface p-6 text-sm text-text outline-none">
          <div>
            <Dialog.Title className="text-xl font-medium">
              Your request
            </Dialog.Title>
            <Dialog.Description className="mt-1 text-xs text-muted">
              {requestMeta(request, now)}
            </Dialog.Description>
          </div>
          <p className="leading-relaxed wrap-anywhere whitespace-pre-wrap">
            {request.text}
          </p>
          <PickTags picks={request.picks} />
          {isOpen && agents.length === 0 ? (
            <ContinueNotice
              what="your request"
              prompt={requestPrompt(request.id, evalName)}
            />
          ) : (
            outcome && (
              <p className="border-t border-line pt-4 wrap-anywhere text-muted">
                {outcome.title && (
                  <span className="font-medium text-text">{outcome.title}</span>
                )}
                {outcome.title && outcome.basis && ": "}
                {outcome.basis}
              </p>
            )
          )}
          {failure && (
            <div role="alert">
              <Notice tone="error" title="It was not withdrawn">
                <p>{failure}</p>
              </Notice>
            </div>
          )}
          <div className="flex justify-end gap-2">
            {isOpen && (
              <Button
                variant="ghost"
                size="lg"
                disabled={isSending}
                onClick={withdraw}
              >
                Withdraw
              </Button>
            )}
            {request.proposal_id && (
              <Button
                size="lg"
                nativeButton={false}
                render={<Link to={proposalPath(request.proposal_id)} />}
              >
                Show the proposal
              </Button>
            )}
            <Dialog.Close render={<Button variant="outline" size="lg" />}>
              Close
            </Dialog.Close>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
