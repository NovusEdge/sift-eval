import { cn } from "@/lib/utils"

/**
 * One bar split by count. Decoration: the words beside it carry the numbers. A part without
 * a colour leaves the track showing.
 */
export function SplitLine({
  parts,
  className,
  ...props
}: {
  parts: { outcome: string; count: number; color?: string }[]
  className?: string
  "data-block"?: string
}) {
  return (
    <span
      aria-hidden
      className={cn("flex h-2 gap-px bg-line", className)}
      {...props}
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
