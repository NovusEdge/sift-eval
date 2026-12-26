import { Dialog } from "@base-ui/react/dialog"
import { X } from "lucide-react"
import { type ReactNode, type Ref, useId, useRef } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"

import {
  type CanvasDoc,
  removeLinks,
  type SketchCard,
  updateCard,
} from "./canvasDoc"
import { linksOf, thingName } from "./canvasEdits"
import { badgeOf, KIND_OF } from "./cardKinds"
import type { StageInfo } from "./stageInfo"

/** The server refuses a longer one. */
const MOST_TITLE = 200
const MOST_TEXT = 4000

export type DialogTarget = { cardId: string } | { stageId: string }

type Change = (update: (doc: CanvasDoc) => CanvasDoc) => void

/** A card or a stage in full: a card's words are edited here, a stage is only read. */
export function CardDialog({
  open,
  onOpenChange,
  target,
  doc,
  change,
  stage,
  onAsk,
  onOpenTasks,
  isReadOnly,
  saveError,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  target: DialogTarget
  doc: CanvasDoc | null
  change: Change
  /** The stage's facts, when the target is one. */
  stage: StageInfo | null
  onAsk: () => void
  onOpenTasks: () => void
  isReadOnly: boolean
  saveError: unknown
}) {
  /** The title of a card, or the text of a note. */
  const firstField = useRef<HTMLInputElement & HTMLTextAreaElement>(null)
  const id = "cardId" in target ? target.cardId : target.stageId
  const card =
    "cardId" in target ? doc?.cards.find((one) => one.id === id) : undefined
  const kind = card?.kind ?? stage?.kind
  if (!kind) return null

  const { label, icon: Icon } = KIND_OF[kind]
  const isNote = card?.kind === "instruction"
  const badge = card && badgeOf(card.kind)
  const pinned =
    doc?.cards.filter(
      (one) => one.kind === "instruction" && one.pinned_to === id
    ) ?? []
  const words = { change, isReadOnly, firstField }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-scrim" />
        <Dialog.Popup
          initialFocus={() => {
            const field = firstField.current
            return field && !field.value ? field : true
          }}
          // Left to itself it goes to the canvas's first stage, since the canvas that
          // held the focus is not in the tab order.
          finalFocus={() =>
            document.querySelector<HTMLElement>(
              `.react-flow__node[data-id="${CSS.escape(id)}"]`
            ) ?? true
          }
          className="fixed inset-0 z-50 m-auto flex h-fit max-h-[calc(100%-2rem)] w-[560px] max-w-[calc(100vw-2rem)] flex-col gap-4 overflow-y-auto rounded-2xl border border-line bg-surface p-6 text-sm text-text outline-none"
        >
          <div className="flex items-center gap-2">
            <span className="grid size-8 place-items-center rounded-lg bg-raised [&_svg]:size-5">
              <Icon aria-hidden />
            </span>
            <span className="text-xs text-muted">{label}</span>
            {badge && (
              <span className="rounded-full bg-raised px-2 text-xs">
                {badge}
              </span>
            )}
            <Dialog.Close
              aria-label="Close"
              render={<Button variant="ghost" size="icon-sm" />}
              className="ml-auto"
            >
              <X />
            </Dialog.Close>
          </div>
          {card ? (
            isNote ? (
              <NoteBody card={card} doc={doc!} {...words} />
            ) : (
              <CardBody card={card} {...words} />
            )
          ) : (
            stage && <StageBody stage={stage} onOpenTasks={onOpenTasks} />
          )}
          {card && !isNote && doc && (
            <Links doc={doc} id={id} change={change} isReadOnly={isReadOnly} />
          )}
          {!isNote && pinned.length > 0 && (
            <PinnedNotes notes={pinned} {...words} />
          )}
          <div className="flex items-center gap-2">
            <p role="status" className="mr-auto text-xs wrap-anywhere">
              {saveError ? (
                <span className="text-fail">
                  Not saved:{" "}
                  {saveError instanceof Error
                    ? saveError.message
                    : String(saveError)}
                </span>
              ) : (
                <span className="text-muted">
                  {isReadOnly ? "Read only" : "Saved in canvas.sift"}
                </span>
              )}
            </p>
            <Button variant="outline" size="lg" onClick={onAsk}>
              Ask
            </Button>
            <Dialog.Close render={<Button size="lg" />}>Done</Dialog.Close>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

type Words = {
  change: Change
  isReadOnly: boolean
  firstField: Ref<HTMLInputElement & HTMLTextAreaElement>
}

function CardBody({
  card,
  change,
  isReadOnly,
  firstField,
}: Words & { card: SketchCard }) {
  const textArea = useRef<HTMLTextAreaElement>(null)
  if (isReadOnly) {
    return (
      <>
        <Dialog.Title className="text-lg font-medium wrap-anywhere">
          {card.title || KIND_OF[card.kind].label}
        </Dialog.Title>
        {card.text && <FullText text={card.text} />}
      </>
    )
  }
  return (
    <>
      <Dialog.Title
        render={
          <Input
            ref={firstField}
            aria-label="Title"
            placeholder="Title"
            className="text-base md:text-base"
            value={card.title}
            maxLength={MOST_TITLE}
            onChange={(event) => {
              const { value } = event.target
              change((doc) => updateCard(doc, card.id, { title: value }))
            }}
            onKeyDown={(event) => {
              if (event.key !== "Enter" || event.nativeEvent.isComposing) return
              event.preventDefault()
              textArea.current?.focus()
            }}
          />
        }
      />
      <CardText
        ref={textArea}
        label="Text"
        card={card}
        change={change}
        className="min-h-32"
      />
    </>
  )
}

/** A card's text, saved on every key: the canvas's saver waits for a pause. */
function CardText({
  ref,
  label,
  card,
  change,
  className,
}: {
  ref?: Ref<HTMLTextAreaElement>
  label: string
  card: SketchCard
  change: Change
  className?: string
}) {
  return (
    <Textarea
      ref={ref}
      aria-label={label}
      placeholder={label}
      value={card.text}
      maxLength={MOST_TEXT}
      className={cn("shrink-0 text-sm text-text", className)}
      onChange={(event) => {
        const { value } = event.target
        change((doc) => updateCard(doc, card.id, { text: value }))
      }}
    />
  )
}

function FullText({ text }: { text: string }) {
  return <p className="wrap-anywhere whitespace-pre-wrap">{text}</p>
}

function NoteBody({
  card,
  doc,
  change,
  isReadOnly,
  firstField,
}: Words & { card: SketchCard; doc: CanvasDoc }) {
  return (
    <>
      <Dialog.Title className="sr-only">Instruction</Dialog.Title>
      {card.title && <p className="text-base wrap-anywhere">{card.title}</p>}
      {isReadOnly ? (
        <FullText text={card.text} />
      ) : (
        <CardText
          ref={firstField}
          label="Instruction"
          card={card}
          change={change}
          className="min-h-32"
        />
      )}
      {card.pinned_to && (
        <div className="flex items-center gap-2">
          <p className="min-w-0 wrap-anywhere text-muted">
            Pinned to{" "}
            <span className="text-text">{thingName(doc, card.pinned_to)}</span>
          </p>
          {!isReadOnly && (
            <Button
              variant="outline"
              size="sm"
              onClick={() =>
                change((doc) => updateCard(doc, card.id, { pinned_to: null }))
              }
            >
              Unpin
            </Button>
          )}
        </div>
      )}
    </>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2">
      <h3 id={id} className="text-xs text-muted">
        {title}
      </h3>
      {children}
    </section>
  )
}

function Links({
  doc,
  id,
  change,
  isReadOnly,
}: {
  doc: CanvasDoc
  id: string
  change: Change
  isReadOnly: boolean
}) {
  const { linksIn, linksOut } = linksOf(doc, id)
  const lists = [
    { title: "Links in", preposition: "from", links: linksIn },
    { title: "Links out", preposition: "to", links: linksOut },
  ]
  return lists.map(
    ({ title, preposition, links }) =>
      links.length > 0 && (
        <Section key={title} title={title}>
          <ul className="flex flex-col gap-1">
            {links.map(({ linkId, name }) => (
              <li key={linkId} className="flex items-center gap-2">
                <span className="min-w-0 flex-1 wrap-anywhere">{name}</span>
                {!isReadOnly && (
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Remove the link ${preposition} ${name}`}
                    onClick={() => change((doc) => removeLinks(doc, [linkId]))}
                  >
                    <X />
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )
  )
}

function PinnedNotes({
  notes,
  change,
  isReadOnly,
}: {
  notes: SketchCard[]
  change: Change
  isReadOnly: boolean
}) {
  return (
    <Section title="Instructions pinned here">
      {notes.map((note) => (
        <div key={note.id} className="flex flex-col gap-1">
          {note.title && <p className="wrap-anywhere">{note.title}</p>}
          {isReadOnly ? (
            <FullText text={note.text} />
          ) : (
            <CardText label="Instruction" card={note} change={change} />
          )}
        </div>
      ))}
    </Section>
  )
}

function StageBody({
  stage: { title, facts, result, tasks, configs },
  onOpenTasks,
}: {
  stage: StageInfo
  onOpenTasks: () => void
}) {
  return (
    <>
      <Dialog.Title className="text-lg font-medium wrap-anywhere">
        {title}
      </Dialog.Title>
      <ul className="flex flex-col gap-1 font-mono text-xs text-muted">
        {facts.map((fact) => (
          <li key={fact}>{fact}</li>
        ))}
      </ul>
      {result && (
        <p className={result.isAmber ? "text-undecided" : undefined}>
          {result.text}
        </p>
      )}
      {tasks && (
        <>
          <ul className="flex max-h-64 shrink-0 flex-col gap-2 overflow-y-auto">
            {tasks.map(({ name, prompt }) => (
              <li key={name} className="wrap-anywhere">
                <p className="font-mono">{name}</p>
                <p className="text-muted">{prompt.trim().split("\n")[0]}</p>
              </li>
            ))}
          </ul>
          <Button
            variant="outline"
            className="self-start"
            onClick={onOpenTasks}
          >
            Open all tasks
          </Button>
        </>
      )}
      {configs && (
        <ul className="flex max-h-64 shrink-0 flex-col gap-1 overflow-y-auto font-mono">
          {configs.map((name) => (
            <li key={name} className="wrap-anywhere">
              {name}
            </li>
          ))}
        </ul>
      )}
      <Dialog.Description className="text-muted">
        Changes to the eval go through a proposal: ask the agent.
      </Dialog.Description>
    </>
  )
}
