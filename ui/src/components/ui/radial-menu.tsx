// Adapted from animate-ui's Radial Menu (https://animate-ui.com), by arhamkhnz and Skyleen.
// MIT + Commons Clause: https://github.com/imskyleen/animate-ui/blob/main/LICENSE.md
"use client"

import { ContextMenu } from "@base-ui/react/context-menu"
import type { LucideIcon } from "lucide-react"
import {
  AnimatePresence,
  motion,
  useReducedMotion,
  type Transition,
} from "motion/react"
import { useRef, useState, type ReactNode } from "react"

import { cn } from "@/lib/utils"
import {
  slotAngle,
  WHEEL_SLOTS,
  type Compass,
} from "@/screens/eval/canvas/wheelGeometry"

export type RadialItem = {
  slot: Compass
  label: string
  sentence: string
  shortcut?: string
  icon: LucideIcon
  isDisabled?: boolean
  isDestructive?: boolean
}

type PointerTarget = {
  target: EventTarget | null
  clientX: number
  clientY: number
}

const MENU_TRANSITION: Transition = {
  type: "spring",
  stiffness: 420,
  damping: 32,
  mass: 1,
}

const OUTER_RING_WIDTH = 12
const OUTER_GAP = 8
const INNER_GAP = 8
const ICON_SIZE = 18
const ITEM_WIDTH = 64
const ITEM_HEIGHT = 44

function polarToCartesian(radius: number, degrees: number) {
  // SVG measures from the positive x axis; slot angles start at the top.
  const radians = ((degrees - 90) * Math.PI) / 180
  return { x: Math.cos(radians) * radius, y: Math.sin(radians) * radius }
}

function wedgePath(slot: Compass, outerRadius: number, innerRadius: number) {
  const halfSlice = 180 / WHEEL_SLOTS.length
  const startDegrees = slotAngle(slot) - halfSlice
  const endDegrees = slotAngle(slot) + halfSlice
  const outerStart = polarToCartesian(outerRadius, startDegrees)
  const outerEnd = polarToCartesian(outerRadius, endDegrees)
  const innerStart = polarToCartesian(innerRadius, startDegrees)
  const innerEnd = polarToCartesian(innerRadius, endDegrees)

  return `
    M ${outerStart.x} ${outerStart.y}
    A ${outerRadius} ${outerRadius} 0 0 1 ${outerEnd.x} ${outerEnd.y}
    L ${innerEnd.x} ${innerEnd.y}
    A ${innerRadius} ${innerRadius} 0 0 0 ${innerStart.x} ${innerStart.y}
    Z
  `
}

function Wheel({
  children,
  items,
  isOpen,
  onOpenChange,
  onSelect,
  anchor,
  size,
  bandWidth,
}: {
  children?: ReactNode
  items: RadialItem[]
  isOpen: boolean
  onOpenChange: (isOpen: boolean) => void
  onSelect: (item: RadialItem) => void
  anchor?: { getBoundingClientRect: () => DOMRect }
  size: number
  bandWidth: number
}) {
  const [activeSlot, setActiveSlot] = useState<Compass | null>(null)
  const itemRefs = useRef<Partial<Record<Compass, HTMLElement | null>>>({})
  const isMotionReduced = useReducedMotion()

  const radius = size / 2
  const ringInnerRadius = radius - OUTER_RING_WIDTH
  const wedgeOuterRadius = ringInnerRadius - OUTER_GAP
  const wedgeInnerRadius = wedgeOuterRadius - bandWidth
  const iconRadius = (wedgeOuterRadius + wedgeInnerRadius) / 2
  const hubRadius = Math.max(wedgeInnerRadius - INNER_GAP, 0)
  // Inset so the text stays inside the circle.
  const hubTextSize = hubRadius * 1.7

  const bySlot = new Map(items.map((item) => [item.slot, item]))
  const activeItem = activeSlot ? bySlot.get(activeSlot) : undefined

  return (
    <ContextMenu.Root
      open={isOpen}
      onOpenChange={(nextOpen) => {
        onOpenChange(nextOpen)
        if (!nextOpen) setActiveSlot(null)
      }}
    >
      {children}

      <AnimatePresence>
        {isOpen && (
          <ContextMenu.Portal keepMounted>
            <ContextMenu.Positioner
              anchor={anchor}
              align="center"
              sideOffset={({ positioner }) => -positioner.height / 2}
              // The default flips, which leaves a centred wheel cut off at the window's edge.
              collisionAvoidance={{ side: "shift", align: "shift" }}
              className="z-50 outline-none"
            >
              <ContextMenu.Popup
                style={{ width: size, height: size }}
                className="relative overflow-hidden rounded-full shadow-xl outline-none"
                render={
                  <motion.div
                    className="absolute inset-0"
                    initial={{ opacity: 0, scale: 0.5 }}
                    animate={{ opacity: 1, scale: 1 }}
                    exit={{ opacity: 0, scale: 0.5 }}
                    transition={
                      isMotionReduced ? { duration: 0 } : MENU_TRANSITION
                    }
                  />
                }
              >
                <svg
                  className="absolute inset-0 size-full"
                  viewBox={`${-radius} ${-radius} ${size} ${size}`}
                >
                  {WHEEL_SLOTS.map((slot) => {
                    const item = bySlot.get(slot)
                    const isLit =
                      activeSlot === slot && item != null && !item.isDisabled
                    const center = polarToCartesian(iconRadius, slotAngle(slot))
                    const Icon = item?.icon
                    const content = item && Icon && (
                      <>
                        <Icon size={ICON_SIZE} aria-hidden />
                        <span className="text-xs">{item.label}</span>
                      </>
                    )
                    const contentClassName = cn(
                      "flex size-full flex-col items-center justify-center gap-0.5 rounded-md text-text outline-none",
                      item?.isDestructive && "text-fail",
                      item?.isDisabled && "text-muted opacity-50"
                    )

                    return (
                      <g
                        key={slot}
                        className={cn(
                          item && !item.isDisabled && "cursor-pointer"
                        )}
                        onMouseEnter={() => {
                          if (!item) return
                          setActiveSlot(slot)
                          itemRefs.current[slot]?.focus()
                        }}
                        onClick={(event) => {
                          // A click on the item itself bubbles here and would select twice.
                          const element = itemRefs.current[slot]
                          if (!element?.contains(event.target as Node))
                            element?.click()
                        }}
                      >
                        <path
                          d={wedgePath(slot, radius, ringInnerRadius)}
                          className={cn(
                            "stroke-line",
                            isLit ? "fill-accent" : "fill-raised"
                          )}
                        />
                        <path
                          d={wedgePath(
                            slot,
                            wedgeOuterRadius,
                            wedgeInnerRadius
                          )}
                          className={cn(
                            "stroke-line",
                            isLit
                              ? "fill-[color-mix(in_oklch,var(--color-accent)_18%,var(--color-raised))]"
                              : "fill-raised"
                          )}
                        />
                        {item && (
                          <foreignObject
                            x={center.x - ITEM_WIDTH / 2}
                            y={center.y - ITEM_HEIGHT / 2}
                            width={ITEM_WIDTH}
                            height={ITEM_HEIGHT}
                          >
                            {item.isDisabled ? (
                              // Not a ContextMenu.Item: Base UI keeps disabled items focusable.
                              <div
                                role="menuitem"
                                aria-disabled
                                className={contentClassName}
                              >
                                {content}
                              </div>
                            ) : (
                              <ContextMenu.Item
                                ref={(element: HTMLElement | null) => {
                                  itemRefs.current[slot] = element
                                }}
                                onFocus={() => setActiveSlot(slot)}
                                onClick={() => onSelect(item)}
                                aria-description={item.sentence}
                                className={contentClassName}
                              >
                                {content}
                              </ContextMenu.Item>
                            )}
                          </foreignObject>
                        )}
                      </g>
                    )
                  })}

                  <circle r={hubRadius} className="fill-surface stroke-line" />
                  {activeItem ? (
                    <foreignObject
                      x={-hubTextSize / 2}
                      y={-hubTextSize / 2}
                      width={hubTextSize}
                      height={hubTextSize}
                      className="pointer-events-none"
                    >
                      <div className="flex size-full flex-col items-center justify-center text-center">
                        <p className="line-clamp-3 text-xs text-text">
                          {activeItem.sentence}
                        </p>
                        {activeItem.shortcut && (
                          <p className="font-mono text-xs text-muted">
                            {activeItem.shortcut}
                          </p>
                        )}
                      </div>
                    </foreignObject>
                  ) : (
                    <circle r={3} className="fill-none stroke-line" />
                  )}
                </svg>
              </ContextMenu.Popup>
            </ContextMenu.Positioner>
          </ContextMenu.Portal>
        )}
      </AnimatePresence>
    </ContextMenu.Root>
  )
}

export function RadialMenu({
  children,
  itemsAt,
  onSelect,
  openAt,
  onOpenAtClose,
  size = 280,
  bandWidth = 62,
}: {
  /** The area a right-click opens the wheel on. */
  children: ReactNode
  /** The items for what is under the pointer, read when the menu opens. */
  itemsAt: (event: PointerTarget) => RadialItem[] | null
  onSelect: (item: RadialItem) => void
  /** Open from code, centred on a point in client coordinates (e.g. a link dropped on the pane). */
  openAt?: { x: number; y: number; items: RadialItem[] } | null
  onOpenAtClose?: () => void
  size?: number
  bandWidth?: number
}) {
  const [isOpen, setIsOpen] = useState(false)
  const [items, setItems] = useState<RadialItem[]>([])

  /** False when there is no wheel for this point. */
  function readItems(point: PointerTarget) {
    const found = itemsAt(point)
    if (found) setItems(found)
    return found != null
  }

  return (
    <>
      <Wheel
        items={items}
        isOpen={isOpen}
        onOpenChange={setIsOpen}
        onSelect={onSelect}
        size={size}
        bandWidth={bandWidth}
      >
        <ContextMenu.Trigger
          className="size-full"
          onContextMenu={(event) => {
            if (readItems(event)) return
            event.preventBaseUIHandler()
            // Base UI also cancels the browser's menu from a document listener.
            event.stopPropagation()
          }}
          // A long press opens the wheel without a contextmenu event on some browsers.
          onTouchStart={(event) => {
            const { clientX, clientY } = event.touches[0]
            if (!readItems({ target: event.target, clientX, clientY })) {
              event.preventBaseUIHandler()
            }
          }}
        >
          {children}
        </ContextMenu.Trigger>
      </Wheel>

      {openAt && (
        <Wheel
          items={openAt.items}
          isOpen
          onOpenChange={(nextOpen) => {
            if (!nextOpen) onOpenAtClose?.()
          }}
          onSelect={onSelect}
          anchor={{
            getBoundingClientRect: () => new DOMRect(openAt.x, openAt.y, 0, 0),
          }}
          size={size}
          bandWidth={bandWidth}
        />
      )}
    </>
  )
}
