import { MessageSquare } from "lucide-react"
import { useEffect, useRef } from "react"

import { Button } from "@/components/ui/button"
import { askAgent, usesFixtures } from "@/lib/api"
import { programName } from "@/lib/data/agentName"
import { Link, screenPathIn } from "@/lib/route"
import { type Failure, savingFailure } from "@/screens/proposals/answering"
import { requestPrompt } from "@/screens/proposals/commands"
import { Notice } from "@/screens/proposals/effect/Notice"
import { useOpenEval } from "@/shell/connectedAgents"

import { Composer, ComposerButton, ComposerDock } from "./Composer"
import { clearSent, isBlank, useDraft } from "./drafts"
import { keptState } from "./kept"
import { picksToSend } from "./picks"
import { useKnownTrials } from "./useKnownTrials"

const SENT_SHOWN_MS = 10_000

/** Of each eval. A send can end on another screen than the one it was started on. */
const bars = keptState<{
  isOpen: boolean
  isSending: boolean
  failure: Failure | null
  /** What to say of a message that went. */
  sent: string | null
  /** What is drawn next takes the focus, because the control that had it goes. */
  movesFocus: boolean
}>({
  isOpen: false,
  isSending: false,
  failure: null,
  sent: null,
  movesFocus: false,
})

const BAR = "data-request-bar"
const hasFocus = () => document.activeElement?.closest(`[${BAR}]`) != null

/** "Write to the agent", on every screen of an eval. Nothing on the home. */
export function RequestBar() {
  const { name } = useOpenEval()
  // The sample data has no server to keep a request.
  if (name === null || usesFixtures()) return null
  return <OfEval key={name} evalName={name} />
}

function OfEval({ evalName }: { evalName: string }) {
  const { isOpen, sent, movesFocus } = bars.use(evalName)
  const [draft, setDraft] = useDraft(evalName)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (sent === null) return
    const timer = setTimeout(
      () => bars.change(evalName, { sent: null, movesFocus: hasFocus() }),
      SENT_SHOWN_MS
    )
    return () => clearTimeout(timer)
  }, [evalName, sent])

  useEffect(() => {
    if (!movesFocus) return
    const first = box.current?.querySelector<HTMLElement>("textarea, a, button")
    first?.focus({ preventScroll: true })
    bars.change(evalName, { movesFocus: false })
  }, [evalName, movesFocus])

  function fold() {
    setDraft({ isPicking: false })
    bars.change(evalName, { isOpen: false, failure: null, movesFocus: true })
  }

  return (
    <ComposerDock isOpen={isOpen}>
      <div ref={box} {...{ [BAR]: true }}>
        {isOpen ? (
          <OpenBar evalName={evalName} onFold={fold} />
        ) : sent !== null ? (
          <div className="flex flex-wrap items-center gap-x-3 rounded-xl border border-line bg-raised py-1 pr-1.5 pl-3.5 shadow-lg">
            <p role="status">{sent}</p>
            <Button
              variant="ghost"
              nativeButton={false}
              render={<Link to="/eval/proposals" />}
              onClick={() => bars.change(evalName, { sent: null })}
            >
              See it in Proposals
            </Button>
          </div>
        ) : (
          <Button
            variant="outline"
            size="lg"
            onClick={() =>
              bars.change(evalName, { isOpen: true, movesFocus: true })
            }
            className="bg-raised px-3.5 shadow-lg dark:bg-raised dark:hover:bg-line"
          >
            <MessageSquare aria-hidden className="text-muted" />
            {isBlank(draft) ? "Write to the agent" : "Continue your message"}
          </Button>
        )}
      </div>
    </ComposerDock>
  )
}

function OpenBar({
  evalName,
  onFold,
}: {
  evalName: string
  onFold: () => void
}) {
  const [draft, setDraft] = useDraft(evalName)
  const known = useKnownTrials()
  const { agents } = useOpenEval()
  const { isSending, failure } = bars.use(evalName)
  const agent = agents[0] ? programName(agents[0].client) : null
  const isOff = isSending || draft.text.trim() === ""

  async function send({ copiesPrompt = false } = {}) {
    // A second click can come before the render that turns the buttons off.
    if (isOff || bars.read(evalName).isSending) return
    bars.change(evalName, { isSending: true, failure: null })
    try {
      const { id } = await askAgent({
        text: draft.text,
        picks: picksToSend(draft.picks, known),
        page: screenPathIn(location.pathname) + location.search,
      })
      clearSent(evalName, draft)
      const isCopied = copiesPrompt && (await copy(requestPrompt(id, evalName)))
      bars.change(evalName, {
        isOpen: false,
        isSending: false,
        sent: sentWords(agent, copiesPrompt, isCopied),
        movesFocus: hasFocus(),
      })
    } catch (error) {
      bars.change(evalName, {
        isOpen: true,
        isSending: false,
        failure: savingFailure(error, "request"),
      })
    }
  }

  return (
    <div className="flex flex-col gap-2">
      {failure && (
        <div role="alert" className="rounded-xl bg-surface">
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
        isSending={isSending}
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
