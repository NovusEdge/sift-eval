import { useId, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"

import type { Answer } from "./answering"

const NEEDS_TEXT: Partial<Record<Answer, string>> = {
  "send-back": "Write what the agent should change",
  comment: "Write a comment first",
}

export function AnswerBox({
  text,
  onTextChange,
  onAnswer,
  blockOf,
  reason,
}: {
  text: string
  onTextChange: (text: string) => void
  onAnswer: (answer: Answer) => void
  blockOf: (answer: Answer) => string | null
  /** Why a button is off, where nothing else on the page says it. */
  reason: string | null
}) {
  const [missing, setMissing] = useState<string | null>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const reasonId = useId()

  function answer(chosen: Answer) {
    const needed = text.trim() === "" ? NEEDS_TEXT[chosen] : undefined
    setMissing(needed ?? null)
    if (needed) box.current?.focus()
    else onAnswer(chosen)
  }

  const button = (
    chosen: Answer,
    label: string,
    variant: "default" | "outline" | "secondary"
  ) => (
    <Button
      variant={variant}
      size="lg"
      className="px-3.5"
      disabled={blockOf(chosen) !== null}
      aria-describedby={reason || missing ? reasonId : undefined}
      onClick={() => answer(chosen)}
    >
      {label}
    </Button>
  )

  return (
    <div className="flex flex-col gap-3">
      <Textarea
        ref={box}
        aria-label="Your answer to the agent"
        placeholder="Write to the agent (optional)"
        value={text}
        onChange={(event) => {
          setMissing(null)
          onTextChange(event.target.value)
        }}
        className="max-h-60 min-h-22 rounded-sm"
      />
      <div className="flex flex-wrap gap-2">
        {button("accept", "Accept", "default")}
        {button("send-back", "Send back", "outline")}
      </div>
      <div className="flex flex-wrap gap-2">
        {button("reject", "Reject", "secondary")}
        {button("comment", "Comment only", "secondary")}
      </div>
      <p id={reasonId} role="status" className="text-muted empty:hidden">
        {missing ?? reason}
      </p>
    </div>
  )
}
