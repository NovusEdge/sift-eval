import { useEffect, useState } from "react"

import { Copy } from "lucide-react"

import { Button } from "@/components/ui/button"
import type { Proposal, ProposalRevision } from "@/lib/api"

import { AcceptDialog } from "./AcceptDialog"
import {
  type Answer,
  answerBlock,
  type Failure,
  needsConfirmation,
  newerRevision,
} from "./answering"
import { AnswerBox } from "./AnswerBox"
import { continuePrompt } from "./commands"
import { Asked, Comments, Reason } from "./Discussion"
import { clearSent, useDraft } from "./drafts"
import { CheckAnswers } from "./effect/CheckAnswers"
import { ProposalDiff } from "./effect/ProposalDiff"
import { ProposalEffect } from "./effect/ProposalEffect"
import { Notice } from "./effect/Notice"
import { isClosed } from "./proposalList"
import { Regrade } from "./Regrade"
import { TryStep } from "./TryStep"
import { useSend } from "./useSend"
import { WorkProgress } from "./WorkProgress"

export function ProposalColumns({
  proposal,
  revision,
  onShowLatest,
  apply,
  evalName,
  agent,
  grader,
  command,
}: {
  proposal: Proposal
  /** The one on the screen, which can be older than the last. */
  revision: ProposalRevision
  onShowLatest: (proposal: Proposal) => void
  apply: (proposal: Proposal) => void
  evalName: string
  /** The connected agent's name, or null when none serves this eval. */
  agent: string | null
  /** The one `sift grade` has to be told, where it has to. */
  grader?: string | null
  command: string | null
}) {
  const draft = `${evalName}/${proposal.id}`
  const [text, setText] = useDraft(draft)
  const [isConfirming, setConfirming] = useState(false)
  const { send, isSending, failure, savedText, clearFailure } = useSend({
    proposal,
    apply,
  })
  useEffect(() => {
    if (savedText !== null) clearSent(draft, savedText)
  }, [draft, savedText])
  const { state, outdated, regrade_scope: scope } = proposal
  const newer = newerRevision(proposal, revision.digest)
  const blockOf = (answer: Answer) =>
    answerBlock(answer, { state, outdated, newer, isSending })

  async function post(answer: Answer) {
    const sent = answer === "try" ? "" : text
    const wasTaken = await send(answer, revision.digest, sent)
    // Words typed while it was on the way were not sent.
    if (wasTaken && answer !== "try") clearSent(draft, sent)
  }

  function answer(chosen: Answer) {
    if (chosen === "accept" && needsConfirmation(scope)) setConfirming(true)
    else post(chosen)
  }

  const startedBy = agent && `${agent}, when it next calls sift`
  const hasUndelivered = proposal.thread.some(
    (entry) => entry.author === "person" && !entry.delivered_at
  )
  // Typed words stay on the screen even when the proposal was closed under them.
  const hasBox = !isClosed(state) || text !== ""

  return (
    <div className="grid grid-cols-1 items-start gap-12 text-sm xl:grid-cols-[380px_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col gap-8">
        <Asked revision={revision} />
        <Reason revision={revision} />
        <Comments proposal={proposal} />
        {!agent && hasUndelivered && state !== "accepted" && (
          <ContinueNotice prompt={continuePrompt(proposal.id, evalName)} />
        )}
        {(hasBox || failure || newer !== null) && (
          // The scroll container's bottom padding would leave text showing under the box.
          <div className="sticky -bottom-10 flex flex-col gap-3 bg-surface py-3">
            {newer !== null && (
              <Notice
                tone="warn"
                title={`Revision ${newer} has come`}
                action={
                  <Button
                    variant="outline"
                    onClick={() => {
                      // What it said was about the revision that leaves the screen.
                      clearFailure()
                      onShowLatest(proposal)
                    }}
                  >
                    Show it
                  </Button>
                }
              />
            )}
            {outdated.length > 0 && !isClosed(state) && (
              <Notice
                tone="warn"
                title={`${outdated.join(" and ")} changed after this was proposed`}
              >
                <p>
                  The agent has to send a new revision before you can accept.
                </p>
              </Notice>
            )}
            {failure && failure.sent.answer !== "try" && (
              <FailureNotice failure={failure} />
            )}
            {hasBox && (
              <AnswerBox
                text={text}
                onTextChange={setText}
                onAnswer={answer}
                blockOf={blockOf}
                reason={
                  state === "sent_back" && newer === null
                    ? blockOf("accept")
                    : null
                }
              />
            )}
          </div>
        )}
      </div>

      <div className="flex min-w-0 flex-col gap-8">
        {state === "accepted" ? (
          <Regrade
            proposal={proposal}
            revision={revision}
            agent={agent}
            command={command}
          />
        ) : (
          <Effect
            grader={grader}
            proposal={proposal}
            revision={revision}
            isLatest={newer === null}
            agent={agent}
            startedBy={startedBy}
            blocked={blockOf("try")}
            onAllow={() => post("try")}
          />
        )}
        {failure?.sent.answer === "try" && <FailureNotice failure={failure} />}
        <ProposalDiff files={revision.files} />
      </div>

      <AcceptDialog
        isOpen={isConfirming}
        revision={revision}
        scope={scope}
        startedBy={startedBy ?? "You, with sift grade --regrade"}
        isSending={isSending}
        blocked={blockOf("accept")}
        onCancel={() => setConfirming(false)}
        onAccept={async () => {
          await post("accept")
          setConfirming(false)
        }}
      />
    </div>
  )
}

/** Read out by a screen reader as it appears. */
function FailureNotice({ failure }: { failure: Failure }) {
  return (
    <div role="alert">
      <Notice tone={failure.tone} title={failure.title}>
        {failure.text}
      </Notice>
    </div>
  )
}

/** What an unaccepted revision would do, with the try that says more about it. */
function Effect({
  grader,
  proposal,
  revision,
  isLatest,
  agent,
  startedBy,
  blocked,
  onAllow,
}: {
  grader?: string | null
  proposal: Proposal
  revision: ProposalRevision
  /** A try and its progress belong to the last revision. */
  isLatest: boolean
  agent: string | null
  startedBy: string | null
  blocked: string | null
  onAllow: () => void
}) {
  const { state, regrade_scope: scope } = proposal
  const tryout = isLatest ? proposal.tryout : null
  const isWaitingToTry =
    state === "open" && tryout !== null && !tryout.allowed_at && scope !== null
  const isUnknownUntilTried =
    isWaitingToTry && Boolean(revision.preview.not_possible)

  return (
    <>
      {state === "open" && tryout?.allowed_at && tryout.remaining > 0 && (
        <WorkProgress
          title="Trying the check"
          done={tryout.trials - tryout.remaining}
          total={tryout.trials}
          note={`${agent ? `${agent} runs it` : "Your agent runs it when it is connected"}. No saved grade changes.`}
        />
      )}
      {!isUnknownUntilTried && (
        <ProposalEffect preview={revision.preview} grader={grader} />
      )}
      {isWaitingToTry && (
        <TryStep
          revision={revision}
          scope={scope}
          trials={tryout.trials}
          startedBy={startedBy ?? "Your agent, when it next calls sift"}
          blocked={blocked}
          onAllow={onAllow}
        />
      )}
      <CheckAnswers revision={revision} />
    </>
  )
}

function ContinueNotice({ prompt }: { prompt: string }) {
  return (
    <Notice
      tone="info"
      title="Continue in your agent"
      action={
        <Button
          variant="outline"
          onClick={() => navigator.clipboard?.writeText(prompt)}
        >
          <Copy aria-hidden />
          Copy prompt
        </Button>
      }
    >
      <p>
        No agent is connected, so your comment has not arrived. Paste this into
        Claude Code, Codex or another agent that has sift's tools:
      </p>
      <p className="select-all">{prompt}</p>
    </Notice>
  )
}
