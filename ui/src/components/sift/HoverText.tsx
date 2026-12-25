import { Tooltip } from "@base-ui/react/tooltip"
import type { ComponentProps, ReactElement } from "react"

/** The name of a control that shows only an icon, beside it on hover and focus. */
export function HoverText({
  label,
  shortcut,
  side,
  children,
}: Pick<ComponentProps<typeof Tooltip.Positioner>, "side"> & {
  label: string
  /** The key that does the same, shown after the name. */
  shortcut?: string
  /** The control. It keeps an `aria-label` of its own: a tooltip is not read out. */
  children: ReactElement
}) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger render={children} />
      <Tooltip.Portal>
        <Tooltip.Positioner side={side} sideOffset={10} className="z-50">
          <Tooltip.Popup className="flex max-w-72 items-center gap-2 rounded-md border border-line bg-raised px-2 py-1 text-xs text-text shadow-lg">
            {label}
            {shortcut && <kbd className="font-mono text-muted">{shortcut}</kbd>}
          </Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  )
}
