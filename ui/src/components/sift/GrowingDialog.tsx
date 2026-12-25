import { Dialog } from "@base-ui/react/dialog"
import { X } from "lucide-react"
import { AnimatePresence, motion, useReducedMotion } from "motion/react"
import { type ReactNode, type RefObject, useRef } from "react"

import { SymbolButton } from "./SymbolButton"

const PANEL = { width: 1120, height: 700, screenMargin: 32 }
/** The share of the window's height that a dialog sized by its content can reach. */
const MOST_FITTED_HEIGHT = 0.88

/**
 * The transform that lays the centred panel over the element it grows from. Measured when
 * the dialog opens and again when it closes, because the page may have moved in between.
 * It scales about the panel's centre, so the move does not depend on the panel's height,
 * which a fitted panel does not have before its first layout.
 */
function overOrigin(origin: Element | null, panelHeight: number) {
  if (!origin) return { opacity: 0 }
  const { clientWidth, clientHeight } = document.documentElement
  const width = Math.min(PANEL.width, clientWidth - 2 * PANEL.screenMargin)
  const tile = origin.getBoundingClientRect()
  return {
    opacity: 0,
    x: tile.left + tile.width / 2 - clientWidth / 2,
    y: tile.top + tile.height / 2 - clientHeight / 2,
    scaleX: tile.width / width,
    scaleY: tile.height / panelHeight,
  }
}

/** A dialog over the dimmed screen that grows out of a tile and shrinks back into it. */
export function GrowingDialog({
  open,
  onOpenChange,
  originRef,
  title,
  titleMark,
  controls,
  fitsContent = false,
  initialFocus,
  children,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  originRef: RefObject<Element | null>
  title: string
  /** A mark before the title, such as a config's maker. */
  titleMark?: ReactNode
  /** Shown in the header, before the close button. */
  controls?: ReactNode
  /** As high as its content, up to most of the window, instead of one fixed height. */
  fitsContent?: boolean
  /** Focused on opening, instead of the first control. */
  initialFocus?: RefObject<HTMLElement | null>
  children: ReactNode
}) {
  const popupRef = useRef<HTMLDivElement>(null)
  const isMotionReduced = useReducedMotion()
  const transition = {
    duration: isMotionReduced ? 0 : 0.3,
    ease: [0.2, 0.8, 0.2, 1] as const,
  }

  const fixedHeight = `min(${PANEL.height}px, calc(100% - ${2 * PANEL.screenMargin}px))`

  function panelHeight() {
    if (popupRef.current) return popupRef.current.offsetHeight
    const { clientHeight } = document.documentElement
    return fitsContent
      ? clientHeight * MOST_FITTED_HEIGHT
      : Math.min(PANEL.height, clientHeight - 2 * PANEL.screenMargin)
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <Dialog.Portal keepMounted>
            <Dialog.Backdrop
              className="fixed inset-0 z-50 bg-scrim"
              render={
                <motion.div
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={transition}
                />
              }
            />
            <Dialog.Popup
              ref={popupRef}
              initialFocus={initialFocus}
              className="fixed inset-0 z-50 m-auto flex flex-col gap-5 rounded-2xl border border-line bg-surface px-8 py-7 text-sm text-text outline-none"
              style={{
                width: `min(${PANEL.width}px, calc(100% - ${2 * PANEL.screenMargin}px))`,
                height: fitsContent ? "fit-content" : fixedHeight,
                maxHeight: fitsContent
                  ? `${MOST_FITTED_HEIGHT * 100}vh`
                  : undefined,
              }}
              render={
                <motion.div
                  variants={{
                    overOrigin: () =>
                      overOrigin(originRef.current, panelHeight()),
                    open: { opacity: 1, x: 0, y: 0, scaleX: 1, scaleY: 1 },
                  }}
                  initial="overOrigin"
                  animate="open"
                  exit="overOrigin"
                  transition={transition}
                />
              }
            >
              {/* In a narrow window the controls take a line of their own, under the title
                  and the close button. */}
              <header className="flex flex-wrap items-center gap-4">
                {titleMark}
                <Dialog.Title className="min-w-0 flex-1 truncate text-2xl font-medium tracking-tight">
                  {title}
                </Dialog.Title>
                <div className="flex flex-wrap items-center gap-4 empty:hidden max-[52rem]:order-last max-[52rem]:w-full">
                  {controls}
                </div>
                <Dialog.Close
                  render={<SymbolButton label="Close" children={<X />} />}
                />
              </header>
              {children}
            </Dialog.Popup>
          </Dialog.Portal>
        )}
      </AnimatePresence>
    </Dialog.Root>
  )
}
