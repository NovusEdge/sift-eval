import type { ComponentProps, MouseEvent } from "react"

import { TableRow } from "@/components/ui/table"
import type { Filters } from "@/lib/filters"
import { navigate } from "@/lib/route"
import { cn } from "@/lib/utils"

/**
 * A table row that opens a screen when clicked anywhere but on a control of its own. The
 * keyboard and a screen reader need a `Link` to the same place in one of its cells.
 */
export function LinkRow({
  to,
  filters,
  className,
  ...props
}: Omit<ComponentProps<typeof TableRow>, "onClick"> & {
  to: string
  filters: Filters
}) {
  return (
    <TableRow
      onClick={(event) => {
        if (isRowClick(event)) navigate(to, { filters })
      }}
      className={cn("cursor-pointer", className)}
      {...props}
    />
  )
}

/** Whether a click in a row is meant for the row, and not for a control or a selection in it. */
export function isRowClick(event: MouseEvent<HTMLTableRowElement>): boolean {
  const target = event.target as Element
  // React also reports clicks in a trust mark's popover here, though it is drawn elsewhere.
  const isInRow = event.currentTarget.contains(target)
  if (!isInRow || target.closest("a, button")) return false
  // The browser opens a new tab for the link in the row, not for a click beside it.
  const hasModifier =
    event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
  // A drag that selects text in the row ends in a click too.
  const hasSelection = !!window.getSelection()?.toString()
  return !hasModifier && !hasSelection
}
