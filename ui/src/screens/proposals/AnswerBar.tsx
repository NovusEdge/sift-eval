import { Check, type LucideIcon, MessageSquare, Send, X } from "lucide-react"

import { Composer, ComposerIcon } from "@/composer/Composer"
import { type Draft, isBlank } from "@/composer/drafts"
import type { KnownTrials } from "@/composer/picks"
import { programName } from "@/lib/data/agentName"
import { AgentsInBar } from "@/shell/AgentLine"
import { recipientOf, useOpenEval } from "@/shell/connectedAgents"

import type { Answer } from "./answering"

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
  isSending,
  agentName,
  agentId,
  onAnswer,
  blockOf,
}: {
  draft: Draft
  onChange: (change: Partial<Draft>) => void
  known: KnownTrials
  isSending: boolean
  /** Of the agent that proposed it. */
  agentName: string
  /** Of the session that sent the last revision, which gets the answer unless one is chosen. */
  agentId: string | null
  onAnswer: (answer: Answer) => void
  blockOf: (answer: Answer) => string | null
}) {
  const { agents } = useOpenEval()
  const recipient = recipientOf(agents, draft.to, agentId)
  const hasText = draft.text.trim() !== ""
  // Picks alone are the start of an answer too, and Ctrl+Enter must not accept on them.
  const isEmpty = isBlank(draft)
  const main = isEmpty ? "accept" : "send-back"
  const whyOff = (answer: Answer) =>
    blockOf(answer) ?? (hasText ? null : (NEEDS_TEXT[answer] ?? null))
  // The main one is last.
  const shown = isEmpty
    ? (["reject", "accept"] as const)
    : (["reject", "accept", "comment", "send-back"] as const)

  return (
    <Composer
      draft={draft}
      onChange={onChange}
      known={known}
      label="Your answer to the agent"
      placeholder={`Answer ${recipient ? programName(recipient.client) : agentName}`}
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
          shortcut={answer === main ? "Ctrl+Enter" : undefined}
          whyOff={whyOff(answer)}
          isMain={answer === main}
          onClick={() => onAnswer(answer)}
        />
      ))}
    </Composer>
  )
}
