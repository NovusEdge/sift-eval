import { Dialog } from "@base-ui/react/dialog"
import { X } from "lucide-react"
import { AnimatePresence, motion, useReducedMotion } from "motion/react"
import type { ReactNode, RefObject } from "react"

import { SymbolButton } from "./SymbolButton"

const PANEL = { width: 1120, height: 700, screenMargin: 32 }

/**
 * The transform that lays the centred panel over the element it grows from. Measured when
 * the dialog opens and again when it closes, because the page may have moved in between.
 */
function overOrigin(origin: Element | null) {
  if (!origin) return { opacity: 0 }
  const { clientWidth, clientHeight } = document.documentElement
  const width = Math.min(PANEL.width, clientWidth - 2 * PANEL.screenMargin)
  const height = Math.min(PANEL.height, clientHeight - 2 * PANEL.screenMargin)
  const tile = origin.getBoundingClientRect()
  return {
    opacity: 0,
    x: tile.left - (clientWidth - width) / 2,
    y: tile.top - (clientHeight - height) / 2,
    scaleX: tile.width / width,
    scaleY: tile.height / height,
  }
}

/** A dialog over the dimmed screen that grows out of a tile and shrinks back into it. */
export function GrowingDialog({
  open,
  onOpenChange,
  originRef,
  title,
  controls,
  children,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  originRef: RefObject<Element | null>
  title: string
  /** Shown in the header, before the close button. */
  controls?: ReactNode
  children: ReactNode
}) {
  const isMotionReduced = useReducedMotion()
  const transition = {
    duration: isMotionReduced ? 0 : 0.3,
    ease: [0.2, 0.8, 0.2, 1] as const,
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <Dialog.Portal keepMounted>
            <Dialog.Backdrop
              className="fixed inset-0 z-50 bg-surface/70"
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
              className="fixed inset-0 z-50 m-auto flex flex-col gap-5 rounded-sm border border-line bg-surface px-8 py-7 text-sm text-text outline-none"
              style={{
                width: `min(${PANEL.width}px, calc(100% - ${2 * PANEL.screenMargin}px))`,
                height: `min(${PANEL.height}px, calc(100% - ${2 * PANEL.screenMargin}px))`,
                transformOrigin: "0 0",
              }}
              render={
                <motion.div
                  variants={{
                    overOrigin: () => overOrigin(originRef.current),
                    open: { opacity: 1, x: 0, y: 0, scaleX: 1, scaleY: 1 },
                  }}
                  initial="overOrigin"
                  animate="open"
                  exit="overOrigin"
                  transition={transition}
                />
              }
            >
              <header className="flex items-center gap-4">
                <Dialog.Title className="min-w-0 flex-1 truncate text-2xl font-medium tracking-tight">
                  {title}
                </Dialog.Title>
                {controls}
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
