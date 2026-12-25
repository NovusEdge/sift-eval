import { cn } from "@/lib/utils"

/**
 * One bar split by count. Decoration: the words beside it carry the numbers. A part without
 * a colour leaves the track showing.
 */
export function SplitLine({
  parts,
  className,
}: {
  parts: { outcome: string; count: number; color?: string }[]
  className?: string
}) {
  return (
    <span
      aria-hidden
      className={cn(
        "flex h-2 gap-px overflow-hidden rounded-xs bg-line",
        className
      )}
    >
      {parts.map(
        ({ outcome, count, color }) =>
          count > 0 && (
            <span key={outcome} className={color} style={{ flexGrow: count }} />
          )
      )}
    </span>
  )
}
