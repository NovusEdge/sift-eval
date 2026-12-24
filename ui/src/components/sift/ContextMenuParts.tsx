import { ContextMenu } from "@base-ui/react/context-menu"
import type { ComponentProps, SyntheticEvent } from "react"

export function MenuPopup(props: ComponentProps<typeof ContextMenu.Popup>) {
  return (
    <ContextMenu.Portal>
      <ContextMenu.Positioner className="z-50">
        <ContextMenu.Popup
          className="flex max-h-(--available-height) min-w-40 flex-col overflow-y-auto rounded-sm border border-line bg-raised p-1 text-sm text-text outline-none"
          {...props}
        />
      </ContextMenu.Positioner>
    </ContextMenu.Portal>
  )
}

export const MenuItem = (props: ComponentProps<typeof ContextMenu.Item>) => (
  <ContextMenu.Item
    className="cursor-pointer rounded-sm px-3 py-1.5 outline-none data-highlighted:bg-line data-disabled:cursor-default data-disabled:text-muted"
    {...props}
  />
)

/**
 * False for an event from a portal inside the element, such as a dialog or a popup: React's
 * tree still carries it to the element's handlers.
 */
export function isOwnEvent(event: SyntheticEvent): boolean {
  return event.currentTarget.contains(event.target as Element)
}
