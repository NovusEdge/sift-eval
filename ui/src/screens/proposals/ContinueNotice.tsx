import { Copy } from "lucide-react"

import { Button } from "@/components/ui/button"

import { Notice } from "./effect/Notice"

/**
 * For words that no agent has been given: a prompt to paste into one. Either none is
 * connected, or the one that gets them is idle and makes no call that sift could answer.
 */
export function ContinueNotice({
  what,
  prompt,
  idleAgent,
}: {
  /** What has not arrived, such as "your comment". */
  what: string
  prompt: string
  /** The connected agent that gets it, when that one is idle. */
  idleAgent?: string
}) {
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
      {idleAgent ? (
        <p>
          {idleAgent} is connected but idle, so {what} has not arrived. sift
          cannot wake it. Paste this into it:
        </p>
      ) : (
        <p>
          No agent is connected, so {what} has not arrived. Paste this into
          Claude Code, Codex or another agent that has sift's tools:
        </p>
      )}
      <p className="select-all">{prompt}</p>
    </Notice>
  )
}
