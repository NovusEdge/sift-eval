import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

import { positionText, type usePaged } from "./paging"

export function Pager({
  paged: { page, pageCount, start, end, total, size, sizes, goTo, resize },
  unit,
  sizeLabel = "Rows per page",
  className,
}: {
  paged: Omit<ReturnType<typeof usePaged>, "rows">
  unit?: string
  sizeLabel?: string
  className?: string
}) {
  // Against the smallest size, not the chosen one: with 38 rows at 50 a page, a hidden pager
  // would leave no way back to a smaller size.
  if (total <= sizes[0]) return null

  // Focusable while off, or reaching an end would drop the keyboard focus.
  const step = (label: string, to: number) => (
    <Button
      variant="outline"
      size="sm"
      focusableWhenDisabled
      disabled={to < 1 || to > pageCount}
      className="data-disabled:opacity-50"
      onClick={() => goTo(to)}
    >
      {label}
    </Button>
  )

  return (
    <nav
      aria-label="Pages"
      className={cn(
        "flex flex-wrap items-center justify-end gap-4 text-sm",
        className
      )}
    >
      {sizes.length > 1 && (
        <label className="flex items-center gap-2 text-muted">
          {sizeLabel}
          <select
            value={size}
            onChange={(event) => resize(Number(event.target.value))}
            className="h-7 cursor-pointer rounded-lg border border-line bg-surface px-1 text-text outline-ring focus-visible:outline-2"
          >
            {sizes.map((each) => (
              <option key={each} value={each}>
                {each}
              </option>
            ))}
          </select>
        </label>
      )}
      <span aria-live="polite">{positionText(start, end, total, unit)}</span>
      <span className="flex gap-2">
        {step("Previous", page - 1)}
        {step("Next", page + 1)}
      </span>
    </nav>
  )
}
