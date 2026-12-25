import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

export function Tag({
  children,
  title,
  className,
}: {
  children: ReactNode
  title?: string
  className?: string
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center rounded-full border border-line px-2 py-0.5 font-mono text-xs whitespace-nowrap text-muted",
        className
      )}
    >
      {children}
    </span>
  )
}
