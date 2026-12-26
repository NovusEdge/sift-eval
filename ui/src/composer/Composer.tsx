import { Tooltip } from "@base-ui/react/tooltip"
import { type LucideIcon, SquareDashedMousePointer } from "lucide-react"
import {
  createContext,
  type KeyboardEvent,
  type ReactNode,
  useContext,
  useRef,
  useState,
} from "react"
import { createPortal } from "react-dom"

import { HoverText } from "@/components/sift/HoverText"
import { Button } from "@/components/ui/button"
import { InputGroup, InputGroupTextarea } from "@/components/ui/input-group"
import { cn } from "@/lib/utils"

import { type Draft, isBlank } from "./drafts"
import { submitsOn } from "./enterKey"
import { PageMenu } from "./PageMenu"
import type { Target } from "./pickable"
import { PickChips } from "./PickChips"
import { PickedMarks, PickOutline } from "./PickMarks"
import type { Place } from "./place"
import { PlaceChip } from "./PlaceChip"
import {
  type Chosen,
  covers,
  type KnownTrials,
  MOST_PICKS,
  toggled,
} from "./picks"
import { usePicker } from "./usePicker"

/** The element over a screen's bottom edge that holds its bar. ScreenFrame gives it. */
export const ComposerSlot = createContext<HTMLElement | null>(null)

/** Puts a bar over the bottom of the screen, outside what the screen scrolls. */
export function ComposerDock({ children }: { children: ReactNode }) {
  const slot = useContext(ComposerSlot)
  if (!slot) return null
  return createPortal(
    <div className="flex justify-center px-10 pb-5">
      <div className="flex w-160 max-w-full flex-col items-center gap-2 text-sm">
        {children}
      </div>
    </div>,
    slot
  )
}

/**
 * The bar: one line at rest, and what was picked, the text and the buttons on lines of their own
 * once it is written in or holds something. Its controls are icons, named by their hover text.
 */
export function Composer({
  draft,
  onChange,
  known,
  label,
  placeholder,
  askLabel,
  who,
  place = null,
  isDone = false,
  onFocus,
  onSubmit,
  isSending,
  children,
}: {
  draft: Draft
  onChange: (change: Partial<Draft>) => void
  known: KnownTrials
  /** The screen that goes with the message, where one does. */
  place?: Place | null
  /** Names the text box for a screen reader. */
  label: string
  placeholder: string
  /** The page's right click, which puts the thing under it in the bar. */
  askLabel: string
  /** The mark at the left: who gets the message. */
  who: ReactNode
  /** The placeholder says what became of the last message, and there is nothing to do yet. */
  isDone?: boolean
  /** The person starts to write. */
  onFocus?: () => void
  /** Enter with text written, or Ctrl+Enter (Cmd+Enter on a Mac): what the main button does. */
  onSubmit: () => void
  /** The message is on its way, and a change to it now would not go with it. */
  isSending: boolean
  /** `ComposerIcon`s, at the right. */
  children: ReactNode
}) {
  const box = useRef<HTMLTextAreaElement>(null)
  // From the text box's focus until the focus leaves the bar, so that no button moves away
  // under a click on it.
  const [isInUse, setInUse] = useState(false)
  const { text, picks, isPicking } = draft
  const isGrown = isInUse || isPicking || !isBlank(draft)
  const isFull = picks.length >= MOST_PICKS
  // The slim line at rest has no room for it.
  const shownPlace = isGrown ? place : null

  function changePicks(changed: readonly Chosen[]) {
    if (!isSending) onChange({ picks: changed })
  }
  const toggle = ({ id, pick, marks }: Target) =>
    changePicks(
      toggled(picks, {
        id,
        pick,
        marks,
        leftOut: [],
        address: location.pathname + location.search,
      })
    )

  const target = usePicker({
    isOn: isPicking,
    onPick: toggle,
    onStop: () => onChange({ isPicking: false }),
  })

  function onKeyDown(event: KeyboardEvent) {
    if (submitsOn(event.nativeEvent, text.trim() !== "")) {
      event.preventDefault()
      onSubmit()
    } else if (event.key === "Escape") {
      event.preventDefault()
      box.current?.blur()
    }
  }

  return (
    <Tooltip.Provider delay={300}>
      <InputGroup
        // A press on an icon leaves the focus in the text, where typing goes on.
        onMouseDown={(event) => {
          const pressed = event.target as Element
          const isInBar = event.currentTarget.contains(pressed)
          if (isInBar && pressed !== box.current) event.preventDefault()
        }}
        onClick={({ target, currentTarget }) => {
          if (target === currentTarget) box.current?.focus()
        }}
        onBlur={({ currentTarget, relatedTarget }) => {
          if (!currentTarget.contains(relatedTarget)) setInUse(false)
        }}
        className={cn(
          // Its dock takes no clicks, so that the page beside the bar does.
          "pointer-events-auto max-w-full flex-wrap gap-x-1 rounded-3xl bg-raised p-1.75 shadow-xl transition-[width,border-color] duration-200 ease-out motion-reduce:transition-none dark:bg-raised",
          isGrown ? "w-160" : "w-120"
        )}
      >
        {(picks.length > 0 || shownPlace) && (
          <div className="w-full px-1 pt-1 pb-0.5">
            <PickChips
              picks={picks}
              known={known}
              first={shownPlace && <PlaceChip place={shownPlace} />}
              onChange={(changed) => {
                changePicks(changed)
                // The button that took one out went with it.
                if (changed.length < picks.length) box.current?.focus()
              }}
            />
          </div>
        )}
        <InputGroupTextarea
          ref={box}
          aria-label={label}
          placeholder={placeholder}
          value={text}
          readOnly={isSending}
          onFocus={() => {
            setInUse(true)
            onFocus?.()
          }}
          onChange={(event) => onChange({ text: event.target.value })}
          onKeyDown={onKeyDown}
          className={cn(
            isGrown
              ? "max-h-60 min-h-10 basis-full px-2.5"
              : // One line, between the mark and the icons that follow it in the page.
                "order-1 h-8 min-h-8 basis-0 overflow-hidden px-1.5 py-1.5 whitespace-nowrap",
            isDone && "placeholder:text-text"
          )}
        />
        <div className="grid min-w-8 shrink-0 place-items-center">{who}</div>
        {!isDone && (
          <ComposerIcon
            icon={SquareDashedMousePointer}
            label={pickLabel(isPicking, isFull)}
            shortcut={isPicking ? "Esc" : undefined}
            isPressed={isPicking}
            onClick={() => {
              onChange({ isPicking: !isPicking })
              box.current?.focus()
            }}
            className={cn(!isGrown && "order-2")}
          />
        )}
        <div className="order-3 ml-auto flex shrink-0 gap-1">{children}</div>
      </InputGroup>
      <PageMenu
        askLabel={askLabel}
        isPicked={(thing) => picks.some((one) => covers(one, thing))}
        onToggle={toggle}
        bar={box}
      />
      <PickedMarks picks={picks} />
      {target && <PickOutline target={target} />}
    </Tooltip.Provider>
  )
}

function pickLabel(isPicking: boolean, isFull: boolean): string {
  if (isFull) return `${MOST_PICKS} picks are the most for one message`
  return isPicking ? "Stop picking" : "Pick things on the page"
}

/**
 * A button of the bar. It stays reachable while it is off, and its hover text then says why. It
 * has no `disabled` attribute: InputGroup dims everything in it as soon as one control has that.
 */
export function ComposerIcon({
  icon: Icon,
  label,
  shortcut,
  whyOff = null,
  isMain = false,
  isPressed,
  onClick,
  className,
}: {
  icon: LucideIcon
  label: string
  shortcut?: string
  /** Why it does nothing now. Empty where that is plain, as with nothing written yet. */
  whyOff?: string | null
  /** The one that Enter and Ctrl+Enter press. */
  isMain?: boolean
  /** For a switch: whether it is on. */
  isPressed?: boolean
  onClick: () => void
  className?: string
}) {
  const isOff = whyOff !== null
  return (
    <HoverText
      label={whyOff ? `${label}: ${whyOff}` : label}
      shortcut={isOff ? undefined : shortcut}
      side="top"
    >
      <Button
        variant={isMain && !isOff ? "default" : "ghost"}
        size="icon"
        aria-label={label}
        aria-description={whyOff || undefined}
        aria-disabled={isOff || undefined}
        aria-pressed={isPressed}
        onClick={isOff ? undefined : onClick}
        className={cn(
          "rounded-full aria-pressed:bg-primary/20 aria-pressed:text-accent",
          !(isMain && !isOff) && "text-muted",
          isOff &&
            (isMain
              ? "cursor-default bg-line hover:bg-line hover:text-muted dark:hover:bg-line"
              : "cursor-default opacity-40 hover:bg-transparent hover:text-muted dark:hover:bg-transparent"),
          className
        )}
      >
        <Icon aria-hidden />
      </Button>
    </HoverText>
  )
}
