import { Check, type LucideIcon, MessageSquare, Send, X } from "lucide-react"

import { Composer, ComposerIcon } from "@/composer/Composer"
import { type Draft, isBlank } from "@/composer/drafts"
import type { KnownTrials } from "@/composer/picks"
import type { Proposal } from "@/lib/api"
import { programName } from "@/lib/data/agentName"
import { AgentsInBar } from "@/shell/AgentLine"
import { recipientOf, useOpenEval } from "@/shell/connectedAgents"

import { type Answer, offeredAnswers } from "./answering"

const NEEDS_TEXT: Partial<Record<Answer, string>> = {
  "send-back": "write what the agent should change",
  comment: "write a comment first",
}

const LOOKS: Record<
  Exclude<Answer, "try">,
  { label: string; icon: LucideIcon }
> = {
  reject: { label: "Reject", icon: X },
  accept: { label: "Accept", icon: Check },
  comment: { label: "Comment only", icon: MessageSquare },
  "send-back": { label: "Send back", icon: Send },
}

/** The bar on a proposal's page. Its main button is Accept while the bar is empty. */
export function AnswerBar({
  draft,
  onChange,
  known,
  state,
  isSending,
  agentId,
  onAnswer,
  blockOf,
}: {
  draft: Draft
  onChange: (change: Partial<Draft>) => void
  known: KnownTrials
  state: Proposal["state"]
  isSending: boolean
  /** Of the session that sent the last revision, which gets the answer unless one is chosen. */
  agentId: string | null
  onAnswer: (answer: Answer) => void
  blockOf: (answer: Answer) => string | null
}) {
  const { agents } = useOpenEval()
  const recipient = recipientOf(agents, draft.to, agentId)
  const hasText = draft.text.trim() !== ""
  // Picks alone are the start of an answer too, and Enter must not accept on them.
  const isEmpty = isBlank(draft)
  const shown = offeredAnswers(state, { isEmpty })
  const main = shown[shown.length - 1]
  const whyOff = (answer: Answer) =>
    blockOf(answer) ?? (hasText ? null : (NEEDS_TEXT[answer] ?? null))

  return (
    <Composer
      draft={draft}
      onChange={onChange}
      known={known}
      label="Your answer to the agent"
      placeholder={`Answer ${recipient ? programName(recipient.client) : "the agent"}`}
      askLabel="Put this in your answer"
      who={
        <AgentsInBar
          to={draft.to}
          usual={agentId}
          onChoose={(to) => onChange({ to })}
        />
      }
      isSending={isSending}
      onSubmit={() => {
        if (whyOff(main) === null) onAnswer(main)
      }}
    >
      {shown.map((answer) => (
        <ComposerIcon
          key={answer}
          {...LOOKS[answer]}
          label={
            answer === "comment" && answer === main
              ? "Comment"
              : LOOKS[answer].label
          }
          shortcut={
            answer !== main ? undefined : isEmpty ? "Ctrl+Enter" : "Enter"
          }
          whyOff={whyOff(answer)}
          isMain={answer === main}
          onClick={() => onAnswer(answer)}
        />
      ))}
    </Composer>
  )
}
