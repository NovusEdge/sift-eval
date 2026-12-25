import { Copy } from "lucide-react"

import { Button } from "@/components/ui/button"

import { Notice } from "./effect/Notice"

/** For words that no connected agent can be given: a prompt to paste into one. */
export function ContinueNotice({
  what,
  prompt,
}: {
  /** What has not arrived, such as "your comment". */
  what: string
  prompt: string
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
      <p>
        No agent is connected, so {what} has not arrived. Paste this into Claude
        Code, Codex or another agent that has sift's tools:
      </p>
      <p className="select-all">{prompt}</p>
    </Notice>
  )
}
