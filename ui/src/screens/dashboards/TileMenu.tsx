import { ContextMenu } from "@base-ui/react/context-menu"
import { GripVertical } from "lucide-react"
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
} from "@/components/sift/ContextMenuParts"
import { SymbolButton } from "@/components/sift/SymbolButton"

import type { Arrangement } from "./arrange"

const STEPS: { step: Arrangement; label: string }[] = [
  { step: "left", label: "Move left" },
  { step: "right", label: "Move right" },
  { step: "up", label: "Move up" },
  { step: "down", label: "Move down" },
  { step: "wider", label: "Make wider" },
  { step: "narrower", label: "Make narrower" },
  { step: "taller", label: "Make taller" },
  { step: "shorter", label: "Make shorter" },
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
          {onEdit && <MenuItem onClick={onEdit}>Edit chart</MenuItem>}
          <ArrangeItems actionOf={actionOf} />
          <MenuItem onClick={onRemove}>Remove</MenuItem>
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
function ArrangeItems({ actionOf }: ArrangeActions) {
  return STEPS.map(({ step, label }) => {
    const action = actionOf(step)
    return (
      // The menu stays open, since a tile usually goes more than one step.
      <MenuItem
        key={step}
        closeOnClick={false}
        disabled={!action}
        onClick={() => action?.()}
      >
        {label}
      </MenuItem>
    )
  })
}
