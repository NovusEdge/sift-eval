import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

/** Hidden by opacity alone, so the text still names its control for a screen reader. */
export function FadingText({
  isHidden,
  children,
}: {
  isHidden: boolean
  children: ReactNode
}) {
  return (
    <span
      className={cn(
        "min-w-0 truncate transition-opacity duration-200 motion-reduce:transition-none",
        isHidden && "opacity-0"
      )}
    >
      {children}
    </span>
  )
}
