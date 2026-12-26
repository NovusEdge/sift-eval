import { useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import { ComposerDock } from "@/composer/Composer"
import { clearSent, isBlank, NO_DRAFT, useDraft } from "@/composer/drafts"
import { picksToSend } from "@/composer/picks"
import { RequestBar } from "@/composer/RequestBar"
import { useKnownTrials } from "@/composer/useKnownTrials"
import type { Proposal, ProposalRevision } from "@/lib/api"
import { programName } from "@/lib/data/agentName"
import { recipientOf, useOpenEval } from "@/shell/connectedAgents"

import { AcceptDialog, RejectDialog } from "./AcceptDialog"
import { AnswerBar } from "./AnswerBar"
import {
  type Answer,
  answerBlock,
  type Failure,
  newerRevision,
} from "./answering"
import { continuePrompt } from "./commands"
import { ContinueNotice } from "./ContinueNotice"
import { Comments } from "./Comments"
import { Asked, Reason } from "./Discussion"
import { CheckAnswers } from "./effect/CheckAnswers"
import { HiddenTests } from "./effect/HiddenTests"
import { KeptExamples } from "./effect/KeptExamples"
import { KnownRuns } from "./effect/KnownRuns"
import { ProposalDiff } from "./effect/ProposalDiff"
import { ProposalEffect } from "./effect/ProposalEffect"
import { ReferencePatch } from "./effect/ReferencePatch"
import { Notice } from "./effect/Notice"
import { awaitsAgent, openComments } from "./page"
import { isClosed } from "./proposalList"
import { Regrade } from "./Regrade"
import { TryStep } from "./TryStep"
import { useSend } from "./useSend"
import { WorkProgress } from "./WorkProgress"

/** An answer that ends the proposal, so the page asks before it sends one. */
type Closing = "accept" | "reject"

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
  const draftKey = `${evalName}/${proposal.id}`
  const [draft, setDraft] = useDraft(draftKey)
  const known = useKnownTrials()
  const [asking, setAsking] = useState<Closing | null>(null)
  const { send, isSending, failure, savedDraft, clearFailure } = useSend({
    name: draftKey,
    proposal,
    apply,
  })
  useEffect(() => {
    if (savedDraft !== null) clearSent(draftKey, savedDraft)
  }, [draftKey, savedDraft])
  const { state, outdated, regrade_scope: scope } = proposal
  const newer = newerRevision(proposal, revision.digest)
  const blockOf = (answer: Answer) =>
    answerBlock(answer, {
      state,
      outdated,
      notAcceptable: proposal.why_not_acceptable,
      newer,
      isSending,
    })

  async function post(answer: Answer, keepsExamples?: boolean) {
    const wasTaken = await send(revision.digest, {
      answer,
      keepsExamples,
      // A try is no answer, so what is in the bar stays there.
      draft: answer === "try" ? NO_DRAFT : draft,
      picks: answer === "try" ? [] : picksToSend(draft.picks, known),
    })
    if (wasTaken && answer !== "try") clearSent(draftKey, draft)
  }

  function answer(chosen: Answer) {
    if (chosen === "accept" || chosen === "reject") setAsking(chosen)
    else post(chosen)
  }

  const dialogOf = (closing: Closing) => ({
    isOpen: asking === closing,
    isSending,
    blocked: blockOf(closing),
    openComments: openComments(proposal),
    onCancel: () => setAsking(null),
    onConfirm: async (keepsExamples?: boolean) => {
      await post(closing, keepsExamples)
      setAsking(null)
    },
  })
  const { agents } = useOpenEval()
  const lastSender = proposal.revisions.at(-1)?.agent_id ?? null
  // An answer that closes the proposal takes no address, whoever the bar has chosen.
  const told = recipientOf(agents, null, lastSender)
  const message = draft.text.trim()
  const delivery =
    message &&
    ` ${told ? programName(told.client) : "The next agent to call sift"} gets your message.`

  const startedBy = agent && `${agent}, when it next calls sift`
  const hasUndelivered = proposal.thread.some(awaitsAgent)
  // A draft stays on the screen even when the proposal was closed under it.
  const hasBar =
    !isClosed(state) || !isBlank(draft) || failure !== null || newer !== null

  return (
    <div className="grid grid-cols-1 items-start gap-12 text-sm xl:grid-cols-[380px_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col gap-8">
        <Asked revision={revision} />
        <Reason revision={revision} />
        <Comments proposal={proposal} apply={apply} />
        {!agent && hasUndelivered && state !== "accepted" && (
          <ContinueNotice
            what="your comment"
            prompt={continuePrompt(proposal.id, evalName)}
          />
        )}
      </div>

      {hasBar ? (
        <ComposerDock>
          <div className="pointer-events-auto flex w-full flex-col gap-2 *:rounded-xl *:bg-surface empty:hidden">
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
          </div>
          <AnswerBar
            draft={draft}
            onChange={setDraft}
            known={known}
            state={state}
            isSending={isSending}
            agentId={lastSender}
            onAnswer={answer}
            blockOf={blockOf}
          />
        </ComposerDock>
      ) : (
        <RequestBar />
      )}

      <div className="flex min-w-0 flex-col gap-8">
        {state === "accepted" ? (
          <>
            {/* A new task has no saved trial to grade again. */}
            {!revision.new_task && (
              <Regrade
                proposal={proposal}
                revision={revision}
                agent={agent}
                command={command}
              />
            )}
            <KeptExamples
              kept={proposal.kept_examples}
              isReference={revision.new_task !== null}
            />
          </>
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
        <ProposalDiff
          files={revision.files}
          revision={proposal.revisions.indexOf(revision) + 1}
        />
        {revision.new_task && (
          <ReferencePatch patch={revision.new_task.patch} />
        )}
      </div>

      <AcceptDialog
        {...dialogOf("accept")}
        revision={revision}
        scope={scope}
        delivery={delivery}
        startedBy={startedBy ?? "You, with sift grade --regrade"}
      />
      <RejectDialog
        {...dialogOf("reject")}
        revision={revision}
        delivery={delivery}
        message={message}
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
          title={revision.new_task ? "Trying the task" : "Trying the check"}
          done={tryout.trials - tryout.remaining}
          total={tryout.trials}
          note={`${agent ? `${agent} runs it` : "Your agent runs it when it is connected"}. No saved grade changes.`}
        />
      )}
      <HiddenTests revision={revision} tryout={tryout} />
      <KnownRuns revision={revision} />
      {!isUnknownUntilTried && !revision.new_task && (
        <ProposalEffect revision={revision} grader={grader} />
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
