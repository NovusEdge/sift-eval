import { cn } from "@/lib/utils"

/** An instruction, drawn as a note. */
export function StickyCard({
  title,
  text,
  isSelected,
}: {
  title: string
  text: string
  isSelected?: boolean
}) {
  return (
    <div
      className={cn(
        "relative w-[180px] rounded-lg border border-[color-mix(in_oklch,var(--color-undecided)_40%,var(--color-line))] bg-[color-mix(in_oklch,var(--color-undecided)_14%,var(--color-surface))] p-3 text-sm text-text",
        isSelected && "ring-2 ring-text"
      )}
    >
      {title && <p className="wrap-anywhere">{title}</p>}
      {text && (
        <p className="line-clamp-6 wrap-anywhere whitespace-pre-line">{text}</p>
      )}
      {!title && !text && <p className="text-muted">Empty note</p>}
      {/* The folded corner: its outer half covers the note's corner in the canvas's colour. */}
      <span
        aria-hidden
        className="absolute -right-1.5 -bottom-1.5 size-3 rotate-45 border-l border-[color-mix(in_oklch,var(--color-undecided)_40%,var(--color-line))] bg-background"
      />
    </div>
  )
}
