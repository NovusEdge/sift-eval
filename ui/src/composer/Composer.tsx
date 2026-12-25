import { ChevronDown, SquareDashedMousePointer } from "lucide-react"
import { motion, useReducedMotion } from "motion/react"
import {
  type ComponentProps,
  createContext,
  type KeyboardEvent,
  type ReactNode,
  useContext,
  useRef,
} from "react"
import { createPortal } from "react-dom"

import { Button } from "@/components/ui/button"
import {
  InputGroup,
  InputGroupAddon,
  InputGroupTextarea,
} from "@/components/ui/input-group"
import { Kbd } from "@/components/ui/kbd"
import { cn } from "@/lib/utils"

import type { Draft } from "./drafts"
import type { Target } from "./pickable"
import { PickChips } from "./PickChips"
import { PickedMarks, PickOutline } from "./PickMarks"
import { type Chosen, type KnownTrials, MOST_PICKS, toggled } from "./picks"
import { usePicker } from "./usePicker"

/** The element over a screen's bottom edge that holds its bar. ScreenFrame gives it. */
export const ComposerSlot = createContext<HTMLElement | null>(null)

/** Puts a bar over the bottom of the screen, outside what the screen scrolls. */
export function ComposerDock({
  isOpen,
  children,
}: {
  isOpen: boolean
  children: ReactNode
}) {
  const slot = useContext(ComposerSlot)
  const isMotionReduced = useReducedMotion()
  if (!slot) return null
  return createPortal(
    <div className="flex justify-center px-10 pb-5">
      {/* The button grows into the bar. Typing changes the height too, which needs no motion. */}
      <motion.div
        layout={!isMotionReduced}
        layoutDependency={isOpen}
        transition={{ duration: 0.2, ease: [0.23, 1, 0.32, 1] }}
        className={cn(
          "pointer-events-auto max-w-full text-sm",
          isOpen && "w-[760px]"
        )}
      >
        {children}
      </motion.div>
    </div>,
    slot
  )
}

/** The bar: what was picked, the text, and the buttons that send it. */
export function Composer({
  draft,
  onChange,
  known,
  label,
  placeholder,
  hint,
  onSubmit,
  onFold,
  isSending,
  children,
}: {
  draft: Draft
  onChange: (change: Partial<Draft>) => void
  known: KnownTrials
  /** Names the text box for a screen reader. */
  label: string
  placeholder: string
  /** What happens with the message, or why a button is off. */
  hint?: ReactNode
  /** Ctrl+Enter, or Cmd+Enter on a Mac: what the main button does. */
  onSubmit: () => void
  /** Left out where the bar is always open. */
  onFold?: () => void
  /** The message is on its way, and a change to it now would not go with it. */
  isSending: boolean
  /** The buttons at the right. */
  children: ReactNode
}) {
  const box = useRef<HTMLTextAreaElement>(null)
  const { text, picks, isPicking } = draft
  const isFull = picks.length >= MOST_PICKS

  function changePicks(changed: readonly Chosen[]) {
    if (!isSending) onChange({ picks: changed })
  }

  const target = usePicker({
    isOn: isPicking,
    onPick: ({ id, pick, marks }: Target) =>
      changePicks(
        toggled(picks, {
          id,
          pick,
          marks,
          leftOut: [],
          address: location.pathname + location.search,
        })
      ),
    onStop: () => onChange({ isPicking: false }),
  })

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault()
      onSubmit()
    } else if (event.key === "Escape" && onFold) {
      event.preventDefault()
      onFold()
    }
  }

  return (
    <>
      <InputGroup className="rounded-xl bg-raised shadow-xl dark:bg-raised">
        {picks.length > 0 && (
          <InputGroupAddon
            align="block-start"
            className={cn(onFold && "pr-10")}
          >
            <PickChips
              picks={picks}
              known={known}
              onChange={(changed) => {
                changePicks(changed)
                // The button that took one out went with it.
                if (changed.length < picks.length) box.current?.focus()
              }}
            />
          </InputGroupAddon>
        )}
        <InputGroupTextarea
          ref={box}
          aria-label={label}
          placeholder={placeholder}
          value={text}
          readOnly={isSending}
          onChange={(event) => onChange({ text: event.target.value })}
          onKeyDown={onKeyDown}
          className={cn(
            "max-h-60 min-h-11 w-full px-3.5 pt-3",
            onFold && "pr-10"
          )}
        />
        {onFold && (
          <Button
            variant="ghost"
            size="icon-xs"
            title="Fold"
            aria-label="Fold"
            onClick={onFold}
            className="absolute top-2 right-2 text-muted"
          >
            <ChevronDown aria-hidden />
          </Button>
        )}
        <InputGroupAddon
          align="block-end"
          className="cursor-default flex-wrap gap-y-1.5 font-normal"
        >
          <Button
            variant="ghost"
            size="lg"
            aria-pressed={isPicking}
            onClick={() => {
              onChange({ isPicking: !isPicking })
              // Typing goes on between two picks.
              box.current?.focus()
            }}
            className="text-text aria-pressed:bg-primary/15 aria-pressed:text-accent"
          >
            <SquareDashedMousePointer aria-hidden />
            {isPicking ? "Picking" : "Pick"}
          </Button>
          {isPicking && (
            <span className="flex items-center gap-1.5 text-xs">
              <Kbd>Esc</Kbd> stops
            </span>
          )}
          <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
            {(isFull || hint) && (
              <span className="mr-0.5 text-xs">
                {isFull
                  ? `${MOST_PICKS} picks are the most for one message.`
                  : hint}
              </span>
            )}
            {children}
          </div>
        </InputGroupAddon>
      </InputGroup>
      <PickedMarks picks={picks} />
      {target && <PickOutline target={target} />}
    </>
  )
}

/**
 * A button of the bar. It stays reachable while it is off, and has no `disabled` attribute:
 * InputGroup dims everything in it as soon as one control has that.
 */
export function ComposerButton({
  className,
  ...props
}: ComponentProps<typeof Button>) {
  return (
    <Button
      size="lg"
      focusableWhenDisabled
      className={cn(
        "px-3.5 data-disabled:pointer-events-none data-disabled:opacity-50",
        className
      )}
      {...props}
    />
  )
}
