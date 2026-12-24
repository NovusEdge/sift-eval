import type { ReactNode } from "react"

export function Tag({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center rounded-sm border border-line px-2 py-0.5 font-mono text-xs whitespace-nowrap text-muted">
      {children}
    </span>
  )
}
