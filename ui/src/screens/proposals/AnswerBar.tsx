import type { ComponentProps } from "react"

import { Composer, ComposerButton } from "@/composer/Composer"
import { type Draft, isBlank } from "@/composer/drafts"
import type { KnownTrials } from "@/composer/picks"

import type { Answer } from "./answering"

const NEEDS_TEXT: Partial<Record<Answer, string>> = {
  "send-back": "Write what the agent should change",
  comment: "Write a comment first",
}

/** The bar on a proposal's page. Its main button is Accept while the bar is empty. */
export function AnswerBar({
  draft,
  onChange,
  known,
  isSending,
  agentName,
  onAnswer,
  blockOf,
  reason,
}: {
  draft: Draft
  onChange: (change: Partial<Draft>) => void
  known: KnownTrials
  isSending: boolean
  /** Of the agent that proposed it. */
  agentName: string
  onAnswer: (answer: Answer) => void
  blockOf: (answer: Answer) => string | null
  /** Why a button is off, where nothing else on the page says it. */
  reason: string | null
}) {
  const hasText = draft.text.trim() !== ""
  // Picks alone are the start of an answer too, and Ctrl+Enter must not accept on them.
  const main: Answer = isBlank(draft) ? "accept" : "send-back"
  const whyOff = (answer: Answer) =>
    blockOf(answer) ?? (hasText ? null : (NEEDS_TEXT[answer] ?? null))

  const button = (
    answer: Answer,
    label: string,
    variant: ComponentProps<typeof ComposerButton>["variant"]
  ) => {
    const why = whyOff(answer)
    return (
      <ComposerButton
        variant={answer === main ? "default" : variant}
        disabled={why !== null}
        aria-description={why ?? undefined}
        onClick={() => onAnswer(answer)}
      >
        {label}
      </ComposerButton>
    )
  }

  return (
    <Composer
      draft={draft}
      onChange={onChange}
      known={known}
      label="Your answer to the agent"
      placeholder={`Answer ${agentName}, or pick a line or an example`}
      isSending={isSending}
      hint={reason}
      onSubmit={() => {
        if (whyOff(main) === null) onAnswer(main)
      }}
    >
      {button("reject", "Reject", "ghost")}
      {button("comment", "Comment only", "ghost")}
      {button("send-back", "Send back", "outline")}
      {button("accept", "Accept", "outline")}
    </Composer>
  )
}
