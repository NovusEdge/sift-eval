import { ContextMenu } from "@base-ui/react/context-menu"
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  ChevronsDownUp,
  ChevronsLeftRight,
  ChevronsRightLeft,
  ChevronsUpDown,
  GripVertical,
  type LucideIcon,
  Pencil,
  Trash2,
} from "lucide-react"
import {
  createContext,
  type ReactNode,
  type RefObject,
  useContext,
  useState,
} from "react"

import {
  isOwnEvent,
  MenuItem,
  MenuPopup,
  MenuSeparator,
  MenuStep,
  MenuSteps,
} from "@/components/sift/ContextMenuParts"
import { SymbolButton } from "@/components/sift/SymbolButton"

import type { Arrangement } from "./arrange"

type Step = { step: Arrangement; label: string; icon: LucideIcon }

const MOVES: Step[] = [
  { step: "left", label: "Move left", icon: ArrowLeft },
  { step: "right", label: "Move right", icon: ArrowRight },
  { step: "up", label: "Move up", icon: ArrowUp },
  { step: "down", label: "Move down", icon: ArrowDown },
]
const SIZES: Step[] = [
  { step: "wider", label: "Make wider", icon: ChevronsLeftRight },
  { step: "narrower", label: "Make narrower", icon: ChevronsRightLeft },
  { step: "taller", label: "Make taller", icon: ChevronsUpDown },
  { step: "shorter", label: "Make shorter", icon: ChevronsDownUp },
]

type ArrangeActions = {
  /** What a step does, or null when the tile is at an edge or a size limit. */
  actionOf: (step: Arrangement) => (() => void) | null
}

/** For the grip, which lies inside its tile's menu and is not one of the menu's parts. */
const MenuOpenContext = createContext(false)

/**
 * What can be done to a tile, including by keyboard what dragging does with a pointer. Opens
 * on a right click or a long press on the tile, and from its `TileGrip`.
 */
export function TileMenu({
  title,
  onEdit,
  onRemove,
  actionOf,
  children,
}: ArrangeActions & {
  title: string
  /** Left out for a tile with nothing to choose. */
  onEdit?: () => void
  onRemove: () => void
  children: ReactNode
}) {
  const [isOpen, setIsOpen] = useState(false)
  return (
    <MenuOpenContext value={isOpen}>
      <ContextMenu.Root onOpenChange={setIsOpen}>
        <ContextMenu.Trigger
          className="h-full"
          onContextMenu={(event) => {
            if (isOwnEvent(event)) return
            event.preventBaseUIHandler()
            // Base UI also cancels the browser's menu, from a listener on the document.
            event.stopPropagation()
          }}
          onTouchStart={(event) => {
            // A long press where a drag starts would open the menu under the moving tile.
            const target = event.target as Element
            if (isOwnEvent(event) && !target.closest("header, [data-grip]"))
              return
            event.preventBaseUIHandler()
          }}
        >
          {children}
        </ContextMenu.Trigger>
        <MenuPopup aria-label={`${title} options`}>
          {onEdit && (
            <MenuItem icon={Pencil} onClick={onEdit}>
              Edit chart
            </MenuItem>
          )}
          <ArrangeSteps label="Move" steps={MOVES} actionOf={actionOf} />
          <ArrangeSteps label="Size" steps={SIZES} actionOf={actionOf} />
          <MenuSeparator />
          <MenuItem icon={Trash2} isDestructive onClick={onRemove}>
            Remove
          </MenuItem>
        </MenuPopup>
      </ContextMenu.Root>
    </MenuOpenContext>
  )
}

/**
 * A handle to drag the tile by. A mouse click on it does nothing, since the mouse has the
 * right click for the tile's menu. Enter, Space and a tap open the menu from here, because
 * the keyboard and touch have no right click.
 */
export function TileGrip({
  title,
  hasDraggedRef,
}: {
  title: string
  /** Set by the grid once a press has moved far enough to be a drag. */
  hasDraggedRef: RefObject<boolean>
}) {
  const isMenuOpen = useContext(MenuOpenContext)

  // The event the tile's menu listens for, so that the grip needs no menu of its own.
  function openMenu(grip: Element) {
    const { left, bottom } = grip.getBoundingClientRect()
    grip.dispatchEvent(
      new MouseEvent("contextmenu", {
        bubbles: true,
        cancelable: true,
        clientX: left,
        clientY: bottom,
      })
    )
  }
  return (
    <SymbolButton
      size="small"
      label={`Drag to move ${title}. Right click the tile for its options`}
      // What Enter does here. The label above is for the pointer, as hover text.
      aria-label={`Options for ${title}`}
      data-grip
      aria-haspopup="menu"
      aria-expanded={isMenuOpen}
      className="cursor-grab touch-none active:cursor-grabbing"
      onPointerDown={() => {
        hasDraggedRef.current = false
      }}
      // The grid cancels `touchstart` on what it drags by, so a tap fires no click.
      onPointerUp={(event) => {
        if (event.pointerType === "mouse" || hasDraggedRef.current) return
        openMenu(event.currentTarget)
      }}
      onClick={(event) => {
        // `detail` is 0 for Enter and Space, and above it for a mouse click.
        if (event.detail > 0) return
        openMenu(event.currentTarget)
      }}
    >
      <GripVertical />
    </SymbolButton>
  )
}

/** Apart from the menu, so that the steps are worked out only while it is open. */
function ArrangeSteps({
  label,
  steps,
  actionOf,
}: ArrangeActions & { label: string; steps: Step[] }) {
  return (
    <MenuSteps label={label}>
      {steps.map(({ step, label, icon }) => {
        const action = actionOf(step)
        return (
          <MenuStep
            key={step}
            icon={icon}
            label={label}
            disabled={!action}
            onClick={() => action?.()}
          />
        )
      })}
    </MenuSteps>
  )
}
