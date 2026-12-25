import { ContextMenu } from "@base-ui/react/context-menu"
import {
  CircleCheck,
  CircleDashed,
  CircleDot,
  Contrast,
  type LucideIcon,
  Undo2,
} from "lucide-react"
import { motion, useReducedMotion } from "motion/react"
import { type ReactNode, useState } from "react"

import { MenuItem, MenuPopup } from "@/components/sift/ContextMenuParts"
import { PickTags } from "@/components/sift/PickTags"
import { Tag } from "@/components/sift/Tag"
import { Button } from "@/components/ui/button"
import {
  type AgentRequest,
  type ConnectedAgent,
  type ProposalEntry,
  withdrawRequest,
} from "@/lib/api"
import { Link, proposalPath, requestPath } from "@/lib/route"
import { useNow } from "@/lib/useNow"
import { cn } from "@/lib/utils"
import { AgentFace } from "@/shell/AgentFaces"
import { useOpenEval } from "@/shell/connectedAgents"

import { titleAndRest } from "./cardText"
import { Notice } from "./effect/Notice"
import { signsTitle } from "./effect/outcomes"
import {
  type BoardCard,
  boardColumns,
  cardMeta,
  cardNote,
  isClosed,
  listEffect,
} from "./proposalList"
import {
  hasLostItsAgent,
  isOpenRequest,
  requestMeta,
  type RequestOutcome,
  requestOutcome,
} from "./requestList"

const CLOSED_AT_FIRST = 3
const PICKS_ON_A_CARD = 3
const PILL = "rounded-full font-sans"

/**
 * A column for each step. A card cannot be dragged: its column follows its state, and an
 * answer such as accepting is given on the proposal's page, which says what it would run.
 */
export function ProposalBoard({
  entries,
  requests,
  agents,
  onChanged,
}: {
  entries: ProposalEntry[]
  requests: AgentRequest[]
  /** Those that serve this eval now. */
  agents: readonly ConnectedAgent[]
  onChanged: () => void
}) {
  const { asked, withAgent, waiting, closed } = boardColumns(
    entries,
    requests,
    agents
  )
  const [showsAll, setShowsAll] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const shown = showsAll ? closed : closed.slice(0, CLOSED_AT_FIRST)
  const more = closed.length - shown.length

  async function withdraw(id: string) {
    setFailure(null)
    try {
      await withdrawRequest(id)
    } catch (error) {
      setFailure(error instanceof Error ? error.message : String(error))
    } finally {
      // A refusal can mean that the agent answered it meanwhile.
      onChanged()
    }
  }

  const cardProps = { agents, onWithdraw: withdraw }
  return (
    <div className="@container flex flex-col gap-4">
      {failure && (
        <div role="alert">
          <Notice tone="error" title="It was not withdrawn">
            <p>{failure}</p>
          </Notice>
        </div>
      )}
      <div className="grid grid-cols-1 gap-2 @xl:grid-cols-2 @5xl:grid-cols-4">
        <Column
          title="Asked"
          icon={CircleDashed}
          iconClass="text-muted"
          count={asked.length}
          cards={asked}
          empty="What you ask for waits here until an agent gets it."
          {...cardProps}
        />
        <Column
          title="With the agent"
          icon={Contrast}
          iconClass="text-accent"
          count={withAgent.length}
          cards={withAgent}
          empty="Your requests and the proposals you send back are here while the agent works on them."
          {...cardProps}
        />
        <Column
          title="Waiting for you"
          icon={CircleDot}
          iconClass="text-undecided"
          countClass={waiting.length > 0 ? "text-undecided" : undefined}
          count={waiting.length}
          cards={waiting}
          empty="No proposal waits for your answer."
          // Without a row for all four, what needs an answer comes first.
          className="order-first @5xl:order-none"
          {...cardProps}
        />
        <Column
          title="Closed"
          icon={CircleCheck}
          iconClass="text-muted"
          count={closed.length}
          cards={shown}
          empty="Nothing accepted, rejected or withdrawn yet."
          {...cardProps}
        >
          {more > 0 && (
            <Button
              variant="ghost"
              size="sm"
              className="self-start"
              onClick={() => setShowsAll(true)}
            >
              Show {more} more
            </Button>
          )}
        </Column>
      </div>
    </div>
  )
}

function Column({
  title,
  icon: Icon,
  iconClass,
  count,
  countClass = "text-muted",
  cards,
  empty,
  className,
  agents,
  onWithdraw,
  children,
}: {
  title: string
  icon: LucideIcon
  iconClass: string
  count: number
  countClass?: string
  cards: BoardCard[]
  empty: string
  className?: string
  agents: readonly ConnectedAgent[]
  onWithdraw: (id: string) => void
  children?: ReactNode
}) {
  const now = useNow()
  const isMotionReduced = useReducedMotion()
  return (
    <section
      aria-label={title}
      // A lane reaches down the window, so that a short column still reads as a place.
      className={cn(
        "flex min-w-0 flex-col gap-2 rounded-xl bg-raised p-2 @5xl:min-h-[calc(100dvh-10rem)] dark:bg-raised/40",
        className
      )}
    >
      <h2 className="flex h-8 items-center gap-2 px-1.5 text-sm font-medium">
        <Icon aria-hidden className={cn("size-3.5 shrink-0", iconClass)} />
        {title}
        <span className={cn("font-mono font-normal", countClass)}>{count}</span>
      </h2>
      {cards.length === 0 ? (
        <p className="px-1.5 pb-2 text-xs text-muted">{empty}</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {cards.map((card) => (
            // The shared id lets a card travel to its new column when its state changes.
            <motion.li
              key={card.id}
              layout={isMotionReduced ? false : "position"}
              layoutId={isMotionReduced ? undefined : card.id}
              transition={{ duration: 0.25, ease: "easeOut" }}
            >
              {card.kind === "proposal" ? (
                <Link
                  to={proposalPath(card.id)}
                  className={cardClass(isClosed(card.entry.state))}
                >
                  <ProposalFace entry={card.entry} now={now} />
                </Link>
              ) : (
                <RequestCard
                  request={card.request}
                  agents={agents}
                  now={now}
                  onWithdraw={onWithdraw}
                />
              )}
            </motion.li>
          ))}
        </ul>
      )}
      {children}
    </section>
  )
}

const CARD_SHELL =
  "rounded-lg bg-surface text-sm shadow-xs ring-1 ring-text/6 hover:ring-text/20 dark:bg-raised"
const CARD_LINK =
  "flex w-full cursor-pointer flex-col gap-2 p-3 text-left outline-ring focus-visible:outline-2"

const cardClass = (isDone: boolean) =>
  cn(CARD_SHELL, CARD_LINK, isDone && "text-muted")

function ProposalFace({ entry, now }: { entry: ProposalEntry; now: number }) {
  const effect = listEffect(entry)
  const { title, rest } = entry.title
    ? { title: entry.title, rest: entry.reason }
    : titleAndRest(entry.reason)
  return (
    <Face
      title={title}
      // Once it is answered, the answer says more than the reason.
      text={cardNote(entry) ?? rest}
      tags={
        <>
          <Tag className={PILL} title={effect.basis}>
            {effect.title}
          </Tag>
          {entry.state === "open" && entry.signs > 0 && (
            <Tag className={cn(PILL, "text-undecided")}>
              {signsTitle(entry.signs)}
            </Tag>
          )}
        </>
      }
      foot={cardMeta(entry, now)}
    />
  )
}

/**
 * Opens the request's page. A right click or a long press on an open one can withdraw it, and
 * one whose agent is stuck says so under the card, with the button beside it.
 */
function RequestCard({
  request,
  agents,
  now,
  onWithdraw,
}: {
  request: AgentRequest
  agents: readonly ConnectedAgent[]
  now: number
  onWithdraw: (id: string) => void
}) {
  const isOpen = isOpenRequest(request)
  const { started } = useOpenEval()
  const outcome = requestOutcome(request, agents, now, started)
  const to = requestPath(request.id)
  const face = (
    <RequestFace
      request={request}
      outcome={outcome}
      isWithAgent={
        request.state === "taken" && !hasLostItsAgent(request, agents)
      }
      now={now}
    />
  )
  if (!isOpen) {
    return (
      <Link to={to} className={cardClass(true)}>
        {face}
      </Link>
    )
  }
  const isStuck = outcome?.isStuck === true
  const card = (
    <ContextMenu.Root>
      <ContextMenu.Trigger
        render={
          <Link
            to={to}
            className={
              isStuck ? cn(CARD_LINK, "rounded-t-lg") : cardClass(false)
            }
          />
        }
      >
        {face}
      </ContextMenu.Trigger>
      <MenuPopup aria-label="Request options">
        <MenuItem icon={Undo2} onClick={() => onWithdraw(request.id)}>
          Withdraw
        </MenuItem>
      </MenuPopup>
    </ContextMenu.Root>
  )
  if (!isStuck) return card
  return (
    // The button cannot be inside the link, so the card is the two of them.
    <div className={CARD_SHELL}>
      {card}
      <p className="flex items-center justify-between gap-2 border-t border-line py-1.5 pr-1.5 pl-3 text-xs">
        <span className="min-w-0 wrap-anywhere text-undecided">
          {outcome.basis}
        </span>
        <Button
          variant="ghost"
          size="xs"
          onClick={() => onWithdraw(request.id)}
        >
          Withdraw
        </Button>
      </p>
    </div>
  )
}

function RequestFace({
  request,
  outcome,
  isWithAgent,
  now,
}: {
  request: AgentRequest
  outcome: RequestOutcome | null
  isWithAgent: boolean
  now: number
}) {
  const { title, rest } = titleAndRest(request.text)
  const isOpen = isOpenRequest(request)
  return (
    <Face
      title={title}
      mark={
        isWithAgent &&
        request.agent && (
          <AgentFace
            client={request.agent.split(" ")[0]}
            isWorking={outcome === null}
          />
        )
      }
      text={(!isOpen && outcome?.basis) || rest}
      tags={
        <>
          <PickTags picks={request.picks} most={PICKS_ON_A_CARD} />
          {outcome?.title && <Tag className={PILL}>{outcome.title}</Tag>}
        </>
      }
      foot={requestMeta(request, now)}
      status={isOpen && !outcome?.isStuck ? outcome?.basis : undefined}
    />
  )
}

/** As an issue on a board: a title, what it is about, its properties and its age. */
function Face({
  title,
  mark,
  text,
  tags,
  foot,
  status,
}: {
  title: string
  mark?: ReactNode
  text: string
  tags: ReactNode
  foot: string
  /** What keeps it from moving on. */
  status?: string
}) {
  return (
    <>
      <span className="flex items-start justify-between gap-2">
        <span className="line-clamp-2 leading-snug font-medium wrap-anywhere">
          {title}
        </span>
        {mark}
      </span>
      {text && (
        <span className="-mt-1 line-clamp-2 text-xs leading-relaxed wrap-anywhere text-muted">
          {text}
        </span>
      )}
      <span className="flex flex-wrap gap-1.5 empty:hidden">{tags}</span>
      <span className="flex flex-wrap justify-between gap-x-3 text-xs text-muted">
        <span>{foot}</span>
        {status && <span>{status}</span>}
      </span>
    </>
  )
}
