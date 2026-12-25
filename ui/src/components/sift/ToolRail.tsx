import { Tooltip } from "@base-ui/react/tooltip"
import type { ComponentProps, ReactNode } from "react"

import { cn } from "@/lib/utils"

/**
 * A canvas's tools in one vertical rail: a pill of round icon buttons, grouped by short
 * rules. A button's name, and its key when it has one, show beside it on hover and focus.
 */
export function ToolRail({
  label,
  className,
  children,
}: {
  /** What the tools act on, for the toolbar's name: "Canvas tools". */
  label: string
  className?: string
  children: ReactNode
}) {
  return (
    <Tooltip.Provider delay={300}>
      <div
        role="toolbar"
        aria-label={label}
        aria-orientation="vertical"
        className={cn(
          "inline-flex flex-col items-center gap-1 rounded-full border border-line bg-raised p-1.5",
          className
        )}
      >
        {children}
      </div>
    </Tooltip.Provider>
  )
}

export function ToolRailButton({
  label,
  shortcut,
  isPicked,
  className,
  children,
  ...props
}: Omit<ComponentProps<"button">, "aria-label" | "aria-pressed"> & {
  label: string
  /** The key that does the same, shown after the name. */
  shortcut?: string
  /** The tool in use, or a switch that is on. Leave out for a plain action. */
  isPicked?: boolean
}) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger
        {...props}
        aria-label={label}
        aria-pressed={isPicked}
        className={cn(
          "grid size-9 cursor-pointer place-items-center rounded-full text-muted outline-ring transition-colors hover:bg-line hover:text-text focus-visible:outline-2 aria-disabled:pointer-events-none aria-disabled:opacity-40 aria-pressed:bg-accent/15 aria-pressed:text-accent [&_svg]:size-4",
          className
        )}
      >
        {children}
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Positioner side="right" sideOffset={10} className="z-50">
          <Tooltip.Popup className="flex items-center gap-2 rounded-md border border-line bg-raised px-2 py-1 text-xs text-text">
            {label}
            {shortcut && <kbd className="font-mono text-muted">{shortcut}</kbd>}
          </Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  )
}

export function ToolRailSeparator() {
  return <span aria-hidden className="h-px w-4 bg-line" />
}
