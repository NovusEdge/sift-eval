import { MessageSquare } from "lucide-react"
import { useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import { askAgent, usesFixtures } from "@/lib/api"
import { programName } from "@/lib/data/agentName"
import { Link, screenPathIn } from "@/lib/route"
import { type Failure, savingFailure } from "@/screens/proposals/answering"
import { requestPrompt } from "@/screens/proposals/commands"
import { Notice } from "@/screens/proposals/effect/Notice"
import { useOpenEval } from "@/shell/connectedAgents"

import { Composer, ComposerButton, ComposerDock } from "./Composer"
import { clearSent, useDraft } from "./drafts"
import { picksToSend } from "./picks"
import { useKnownTrials } from "./useKnownTrials"

const SENT_SHOWN_MS = 10_000

// Kept outside the bar, which unmounts with its screen: it is still open on the next one.
const openIn = new Set<string>()

/** "Write to the agent", on every screen of an eval. Nothing on the home. */
export function RequestBar() {
  const { name } = useOpenEval()
  // The sample data has no server to keep a request.
  if (name === null || usesFixtures()) return null
  return <OfEval key={name} evalName={name} />
}

function OfEval({ evalName }: { evalName: string }) {
  const [isOpen, setOpen] = useState(() => openIn.has(evalName))
  const [takesFocus, setTakesFocus] = useState(false)
  const [sent, setSent] = useState<string | null>(null)
  const [draft] = useDraft(evalName)
  const hasDraft = draft.text !== "" || draft.picks.length > 0

  useEffect(() => {
    if (sent === null) return
    const timer = setTimeout(() => setSent(null), SENT_SHOWN_MS)
    return () => clearTimeout(timer)
  }, [sent])

  function open(isWanted: boolean) {
    if (isWanted) openIn.add(evalName)
    else openIn.delete(evalName)
    setOpen(isWanted)
    setTakesFocus(isWanted)
  }

  return (
    <ComposerDock isOpen={isOpen}>
      {isOpen ? (
        <OpenBar
          evalName={evalName}
          takesFocus={takesFocus}
          onFold={() => open(false)}
          onSent={(said) => {
            open(false)
            setSent(said)
          }}
        />
      ) : sent !== null ? (
        <div className="flex flex-wrap items-center gap-x-3 rounded-lg border border-line bg-raised py-1 pr-1.5 pl-3.5 shadow-lg">
          <p role="status">{sent}</p>
          <Button
            variant="ghost"
            nativeButton={false}
            render={<Link to="/eval/proposals" />}
            onClick={() => setSent(null)}
          >
            See it in Proposals
          </Button>
        </div>
      ) : (
        <Button
          variant="outline"
          size="lg"
          onClick={() => open(true)}
          className="bg-raised px-3.5 shadow-lg dark:bg-raised dark:hover:bg-line"
        >
          <MessageSquare aria-hidden className="text-muted" />
          {hasDraft ? "Continue your message" : "Write to the agent"}
        </Button>
      )}
    </ComposerDock>
  )
}

function OpenBar({
  evalName,
  takesFocus,
  onFold,
  onSent,
}: {
  evalName: string
  takesFocus: boolean
  onFold: () => void
  onSent: (said: string) => void
}) {
  const [draft, setDraft] = useDraft(evalName)
  const known = useKnownTrials()
  const { agents } = useOpenEval()
  const [isSending, setSending] = useState(false)
  const [failure, setFailure] = useState<Failure | null>(null)
  const agent = agents[0] ? programName(agents[0].client) : null
  const isOff = isSending || draft.text.trim() === ""

  async function send({ copiesPrompt = false } = {}) {
    if (isOff) return
    setSending(true)
    setFailure(null)
    try {
      const { id } = await askAgent({
        text: draft.text,
        picks: picksToSend(draft.picks, known),
        page: screenPathIn(location.pathname) + location.search,
      })
      clearSent(evalName, draft)
      const isCopied = copiesPrompt && (await copy(requestPrompt(id, evalName)))
      onSent(sentWords(agent, copiesPrompt, isCopied))
    } catch (error) {
      setFailure(savingFailure(error, "request"))
      setSending(false)
    }
  }

  return (
    <div className="flex flex-col gap-2">
      {failure && (
        <div role="alert" className="rounded-sm bg-surface">
          <Notice tone={failure.tone} title={failure.title}>
            {failure.text}
          </Notice>
        </div>
      )}
      <Composer
        draft={draft}
        onChange={setDraft}
        known={known}
        label="Your request to the agent"
        placeholder="Ask for a change, such as “these should fail”"
        hint={
          agent
            ? `${agent} gets this with its next call`
            : "No agent is connected. sift keeps this until one is."
        }
        onSubmit={send}
        onFold={onFold}
        takesFocus={takesFocus}
      >
        {!agent && (
          <ComposerButton
            variant="outline"
            disabled={isOff}
            onClick={() => send({ copiesPrompt: true })}
          >
            Send and copy prompt
          </ComposerButton>
        )}
        <ComposerButton disabled={isOff} onClick={() => send()}>
          Send
        </ComposerButton>
      </Composer>
    </div>
  )
}

function sentWords(
  agent: string | null,
  wantsPrompt: boolean,
  isCopied: boolean
): string {
  if (isCopied) return "Sent. Paste the copied prompt into your agent."
  if (wantsPrompt) return "Sent, but the browser did not copy the prompt."
  if (agent) return `Sent. ${agent} gets it with its next call.`
  return "Sent. sift keeps it until an agent is connected."
}

/** False where the browser allows no copying, as on a plain http address of another machine. */
async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}
