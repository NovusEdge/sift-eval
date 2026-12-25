import {
  Check,
  ClipboardPaste,
  MessagesSquare,
  Send as SendIcon,
} from "lucide-react"
import { useEffect, useRef } from "react"

import { HoverText } from "@/components/sift/HoverText"
import { Button } from "@/components/ui/button"
import { askAgent, usesFixtures } from "@/lib/api"
import { programName } from "@/lib/data/agentName"
import { Link, screenPathIn, usePathname, useSearch } from "@/lib/route"
import { type Failure, savingFailure } from "@/screens/proposals/answering"
import { requestPrompt } from "@/screens/proposals/commands"
import { Notice } from "@/screens/proposals/effect/Notice"
import { AgentsInBar } from "@/shell/AgentLine"
import { recipientOf, useOpenEval } from "@/shell/connectedAgents"

import { Composer, ComposerDock, ComposerIcon } from "./Composer"
import { clearSent, isBlank, useDraft } from "./drafts"
import { keptState } from "./kept"
import { OpenRequests } from "./OpenRequests"
import { picksToSend } from "./picks"
import { placeOf } from "./place"
import { useKnownTrials } from "./useKnownTrials"

const SENT_SHOWN_MS = 10_000

/** Of each eval. A send can end on another screen than the one it was started on. */
const bars = keptState<{
  isSending: boolean
  failure: Failure | null
  /** What to say of a message that went. */
  sent: string | null
  /** The request the last message became. */
  lastSent: string | null
  /** What is drawn next takes the focus, because the control that had it goes. */
  movesFocus: boolean
}>({
  isSending: false,
  failure: null,
  sent: null,
  lastSent: null,
  movesFocus: false,
})

const BAR = "data-request-bar"
const hasFocus = () => document.activeElement?.closest(`[${BAR}]`) != null

/** The bar at the bottom of every screen of an eval. Nothing on the home. */
export function RequestBar() {
  const { name } = useOpenEval()
  // The sample data has no server to keep a request.
  if (name === null || usesFixtures()) return null
  return <OfEval key={name} evalName={name} />
}

function OfEval({ evalName }: { evalName: string }) {
  const { isSending, failure, sent, lastSent, movesFocus } = bars.use(evalName)
  const [draft, setDraft] = useDraft(evalName)
  const known = useKnownTrials()
  const { agents, entry } = useOpenEval()
  const box = useRef<HTMLDivElement>(null)
  // The screen the person is on when the message goes, not the one it was started on.
  const page = screenPathIn(usePathname()) + useSearch()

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
    const next = box.current?.querySelector<HTMLElement>("a, button")
    next?.focus({ preventScroll: true })
    bars.change(evalName, { movesFocus: false })
  }, [evalName, movesFocus])

  const agent = agents[0] ? programName(agents[0].client) : null
  // Null with several and no choice: it is not known which one takes the message.
  const recipient = recipientOf(agents, draft.to)
  const only = recipient && programName(recipient.client)
  const isDone = sent !== null && isBlank(draft)
  const isOff = isSending || draft.text.trim() === ""
  const whyOff = isOff ? "" : null

  async function send({ copiesPrompt = false, isByShortcut = false } = {}) {
    // A click leaves the focus in the text, so a focused button means the keyboard pressed it.
    const isByKeyboard =
      isByShortcut || document.activeElement?.tagName === "BUTTON"
    // A second click can come before the render that turns the buttons off.
    if (isOff || bars.read(evalName).isSending) return
    bars.change(evalName, { isSending: true, failure: null })
    try {
      const { id } = await askAgent({
        text: draft.text,
        picks: picksToSend(draft.picks, known),
        page,
        to: draft.to ?? undefined,
      })
      clearSent(evalName, draft)
      const isCopied = copiesPrompt && (await copy(requestPrompt(id, evalName)))
      const hadFocus = hasFocus()
      if (hadFocus) (document.activeElement as HTMLElement).blur()
      bars.change(evalName, {
        isSending: false,
        sent: sentWords({ agent, only, copiesPrompt, isCopied }),
        lastSent: id,
        movesFocus: hadFocus && isByKeyboard,
      })
    } catch (error) {
      bars.change(evalName, {
        isSending: false,
        failure: savingFailure(error, "request"),
      })
    }
  }

  return (
    <ComposerDock>
      {failure && (
        <div
          role="alert"
          className="pointer-events-auto w-full rounded-xl bg-surface"
        >
          <Notice tone={failure.tone} title={failure.title}>
            {failure.text}
          </Notice>
        </div>
      )}
      <OpenRequests lastSent={lastSent} />
      <div
        ref={box}
        {...{ [BAR]: true }}
        className="flex w-full justify-center"
      >
        <Composer
          draft={draft}
          onChange={setDraft}
          known={known}
          label="Your request to the agent"
          placeholder={
            isDone
              ? sent
              : only
                ? `Ask ${only} for a change`
                : "Ask for a change"
          }
          askLabel={`Ask ${only ?? "an agent"} about this`}
          who={
            isDone ? (
              <Check aria-hidden className="size-5 text-accent" />
            ) : (
              <AgentsInBar to={draft.to} onChoose={(to) => setDraft({ to })} />
            )
          }
          place={placeOf(page)}
          isDone={isDone}
          onFocus={() => sent !== null && bars.change(evalName, { sent: null })}
          onSubmit={() => send({ isByShortcut: true })}
          isSending={isSending}
        >
          <ThreadsLink
            waiting={entry?.open_proposals ?? 0}
            onFollow={() => bars.change(evalName, { sent: null })}
          />
          {!isDone && (
            <>
              {!agent && !isBlank(draft) && (
                <ComposerIcon
                  icon={ClipboardPaste}
                  label="Send and copy a prompt for your agent"
                  whyOff={whyOff}
                  onClick={() => send({ copiesPrompt: true })}
                />
              )}
              <ComposerIcon
                icon={SendIcon}
                label="Send"
                shortcut="Ctrl+Enter"
                whyOff={whyOff}
                isMain
                onClick={() => send()}
              />
            </>
          )}
        </Composer>
        <p role="status" className="sr-only">
          {sent}
        </p>
      </div>
    </ComposerDock>
  )
}

/**
 * The way to the board of requests and proposals, which the sidebar has no row for. The number
 * is of the proposals that wait for the person's answer.
 */
function ThreadsLink({
  waiting,
  onFollow,
}: {
  waiting: number
  onFollow: () => void
}) {
  const words =
    waiting > 0
      ? `Threads: ${waiting} ${waiting === 1 ? "waits" : "wait"} for you`
      : "Threads"
  return (
    <HoverText label={words} side="top">
      <Button
        variant="ghost"
        size="icon"
        nativeButton={false}
        aria-label={words}
        render={<Link to="/eval/proposals" />}
        onClick={onFollow}
        className="relative rounded-full text-muted"
      >
        <MessagesSquare aria-hidden />
        {waiting > 0 && (
          <span
            aria-hidden
            className="absolute -top-0.5 -right-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-undecided px-1 font-mono text-[10px] leading-none text-background"
          >
            {waiting}
          </span>
        )}
      </Button>
    </HoverText>
  )
}

function sentWords({
  agent,
  only,
  copiesPrompt,
  isCopied,
}: {
  agent: string | null
  /** The one that gets it, where that is known. */
  only: string | null
  copiesPrompt: boolean
  isCopied: boolean
}): string {
  if (isCopied) return "Sent. Paste the copied prompt into your agent"
  if (copiesPrompt) return "Sent, but the browser did not copy the prompt"
  if (only) return `Sent to ${only}`
  if (agent) return "Sent to your agents"
  return "Kept until an agent connects"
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
