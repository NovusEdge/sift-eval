import { Tooltip } from "@base-ui/react/tooltip"
import {
  type FocusEvent,
  type PointerEvent,
  type SyntheticEvent,
  useEffect,
  useId,
  useRef,
  useState,
} from "react"

import type { TrialListItem } from "@/lib/api"
import { trialPosition } from "@/screens/failures/trialPosition"

import { TrialCard } from "./TrialCard"

const MS_TO_OPEN = 150
/** Covers the gap between two marks, so that the card does not close on the way over it. */
const MS_TO_CLOSE = 100

/**
 * One card for many trial marks, for the trial under the pointer or with the keyboard focus.
 * Spread `hoverProps` on an element around the marks, render `card` anywhere, and put each
 * trial's id in `data-trial-id` on an element around its mark. The card takes no pointer
 * events, so it never blocks a mark. `trials` are those the marks stand for.
 */
export function useTrialHoverCard(trials: readonly TrialListItem[]) {
  const [mark, setMark] = useState<HTMLElement | null>(null)
  const [isOpen, setIsOpen] = useState(false)
  const timer = useRef<number>(undefined)
  /** A clicked mark, whose card stays shut until the pointer leaves it. */
  const clicked = useRef<HTMLElement | null>(null)
  const cardId = useId()

  const trialId = mark?.dataset.trialId
  const trial = trials.find((candidate) => candidate.trial_id === trialId)

  useEffect(() => () => clearTimeout(timer.current), [])

  useEffect(() => {
    if (!isOpen || !mark) return
    const described = mark.querySelector("button") ?? mark
    described.setAttribute("aria-describedby", cardId)
    return () => described.removeAttribute("aria-describedby")
  }, [isOpen, mark, cardId])

  function show(next: HTMLElement) {
    clearTimeout(timer.current)
    const open = () => {
      setMark(next)
      setIsOpen(true)
    }
    if (isOpen) open()
    else timer.current = window.setTimeout(open, MS_TO_OPEN)
  }

  function hide(delay = 0) {
    clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setIsOpen(false), delay)
  }

  const hoverProps = {
    onPointerOver({ target, pointerType }: PointerEvent) {
      if (pointerType === "touch") return
      const next = markAround(target)
      if (next && next === clicked.current) return
      clicked.current = null
      if (next) show(next)
      else hide(MS_TO_CLOSE)
    },
    onPointerLeave() {
      clicked.current = null
      hide(MS_TO_CLOSE)
    },
    onFocusCapture({ target }: FocusEvent) {
      // A click and a tap focus the mark too, and neither asks for the card.
      const next = target.matches(":focus-visible") && markAround(target)
      if (next) show(next)
    },
    onBlurCapture() {
      hide(MS_TO_CLOSE)
    },
    onClickCapture({ target }: SyntheticEvent) {
      clicked.current = markAround(target)
      hide()
    },
  }

  const card = mark && trial && (
    <Tooltip.Root open={isOpen} onOpenChange={(open) => !open && hide()}>
      <Tooltip.Portal>
        {/* Above or below, because the marks beside this one are what gets hovered next. */}
        <Tooltip.Positioner
          anchor={mark}
          side="bottom"
          align="start"
          sideOffset={10}
          collisionPadding={8}
          className="pointer-events-none z-50"
        >
          <Tooltip.Popup
            id={cardId}
            role="tooltip"
            className="pointer-events-none max-h-(--available-height) w-72 overflow-hidden rounded-sm border border-line bg-raised p-3 text-xs text-text shadow-lg transition-[opacity,translate] duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0 data-[side=bottom]:data-starting-style:-translate-y-1 data-[side=top]:data-starting-style:translate-y-1 motion-reduce:transition-none"
          >
            <TrialCard
              key={trial.trial_id}
              trial={trial}
              repeat={trialPosition(trials, trial.trial_id)!.repeat}
              isOpen={isOpen}
            />
          </Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  )

  return { hoverProps, card }
}

const markAround = (target: EventTarget) =>
  (target as Element).closest<HTMLElement>("[data-trial-id]")
