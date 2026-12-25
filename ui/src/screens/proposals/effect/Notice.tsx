import { CircleAlert } from "lucide-react"
import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

const ICON_COLOR = {
  info: "text-muted",
  warn: "text-undecided",
  error: "text-fail",
}

/** A boxed statement about the proposal, with room for what to do about it. */
export function Notice({
  tone = "info",
  title,
  children,
  action,
}: {
  tone?: keyof typeof ICON_COLOR
  title: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="flex flex-wrap items-start gap-3 rounded-xl border border-line px-3.5 py-3 text-sm leading-normal">
      <CircleAlert
        aria-hidden
        className={cn("mt-0.5 size-4 shrink-0", ICON_COLOR[tone])}
      />
      <div className="min-w-0 flex-1 wrap-anywhere">
        <p className="font-medium">{title}</p>
        {children && <div className="mt-0.5 text-muted">{children}</div>}
      </div>
      {action}
    </div>
  )
}
