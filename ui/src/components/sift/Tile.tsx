import { Maximize2 } from "lucide-react"
import type { ReactNode, Ref } from "react"

import { cn } from "@/lib/utils"

import { SymbolButton } from "./SymbolButton"

export function Tile({
  title,
  titleMark,
  isName = false,
  onExpand,
  expandRef,
  actions,
  className,
  ref,
  children,
}: {
  title: string
  /** Drawn in place of the title's text. The title still names the tile on hover. */
  titleMark?: ReactNode
  /** The title is a config's or a task's name, not a label. */
  isName?: boolean
  onExpand?: () => void
  /** The expand button, for a tile that opens from elsewhere and returns focus to it. */
  expandRef?: Ref<HTMLButtonElement>
  /** Shown at the right of the header, before the expand control. */
  actions?: ReactNode
  className?: string
  /** Pass the same ref to a ChartDialog as `originRef` and it grows from this tile. */
  ref?: Ref<HTMLElement>
  children: ReactNode
}) {
  return (
    <section
      ref={ref}
      className={cn(
        "flex min-h-0 min-w-0 flex-col gap-4 rounded-sm border border-line bg-surface p-6 text-sm",
        className
      )}
    >
      <header className="flex min-h-6 items-center gap-2">
        <h2
          title={title}
          className={cn(
            "min-w-0 flex-1 truncate",
            isName ? "font-mono text-base" : "text-muted"
          )}
        >
          {titleMark ?? title}
        </h2>
        {actions}
        {onExpand && (
          <SymbolButton
            ref={expandRef}
            size="small"
            label={`Expand ${title}`}
            onClick={onExpand}
          >
            <Maximize2 />
          </SymbolButton>
        )}
      </header>
      <div className="min-h-0 flex-1">{children}</div>
    </section>
  )
}
