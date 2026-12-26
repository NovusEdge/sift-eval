import { ContextMenu } from "@base-ui/react/context-menu"
import type { LucideIcon } from "lucide-react"
import type { ComponentProps, ReactNode, SyntheticEvent } from "react"

import { cn } from "@/lib/utils"

export function MenuPopup({
  anchor,
  align,
  side,
  ...props
}: ComponentProps<typeof ContextMenu.Popup> &
  /** All only for a menu that no `ContextMenu.Trigger` opens. */
  Pick<
    ComponentProps<typeof ContextMenu.Positioner>,
    "anchor" | "align" | "side"
  >) {
  return (
    <ContextMenu.Portal>
      <ContextMenu.Positioner
        anchor={anchor}
        align={align}
        side={side}
        className="z-50"
      >
        <ContextMenu.Popup
          className="flex max-h-(--available-height) min-w-52 flex-col overflow-y-auto rounded-xl border border-line bg-raised p-1.5 text-sm text-text shadow-lg shadow-black/30 outline-none"
          {...props}
        />
      </ContextMenu.Positioner>
    </ContextMenu.Portal>
  )
}

/** The row every item and submenu trigger of a menu shares. */
export const MENU_ROW =
  "flex cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-1.5 outline-none data-highlighted:bg-line data-disabled:cursor-default data-disabled:text-muted"

export function MenuItem({
  icon: Icon,
  isDestructive = false,
  className,
  children,
  ...props
}: ComponentProps<typeof ContextMenu.Item> & {
  icon?: LucideIcon
  /** Removes something: drawn in the fail colour. */
  isDestructive?: boolean
}) {
  return (
    <ContextMenu.Item
      className={cn(MENU_ROW, isDestructive && "text-fail", className)}
      {...props}
    >
      {Icon && (
        <Icon
          aria-hidden
          className={cn("size-4 shrink-0", !isDestructive && "text-muted")}
        />
      )}
      {children}
    </ContextMenu.Item>
  )
}

export const MenuSeparator = () => (
  <ContextMenu.Separator className="mx-1 my-1.5 h-px shrink-0 bg-line" />
)

/** Steps a person takes several of in a row, as symbols under one label on one line. */
export function MenuSteps({
  label,
  children,
}: {
  label: string
  /** `MenuStep`s. */
  children: ReactNode
}) {
  return (
    <ContextMenu.Group className="flex items-center justify-between gap-6 py-1 pr-1 pl-2.5">
      <ContextMenu.GroupLabel className="text-muted">
        {label}
      </ContextMenu.GroupLabel>
      <span className="flex gap-1">{children}</span>
    </ContextMenu.Group>
  )
}

/** One symbol of `MenuSteps`. The menu stays open, since a step is rarely taken once. */
export function MenuStep({
  icon: Icon,
  label,
  ...props
}: Omit<ComponentProps<typeof ContextMenu.Item>, "children"> & {
  icon: LucideIcon
  /** What the step does, as its name and its hover text. */
  label: string
}) {
  return (
    <ContextMenu.Item
      aria-label={label}
      title={label}
      closeOnClick={false}
      className="flex size-7 cursor-pointer items-center justify-center rounded-md bg-surface outline-none data-highlighted:bg-line data-disabled:cursor-default data-disabled:opacity-35"
      {...props}
    >
      <Icon aria-hidden className="size-4" />
    </ContextMenu.Item>
  )
}

/**
 * False for an event from a portal inside the element, such as a dialog or a popup: React's
 * tree still carries it to the element's handlers.
 */
export function isOwnEvent(event: SyntheticEvent): boolean {
  return event.currentTarget.contains(event.target as Element)
}
