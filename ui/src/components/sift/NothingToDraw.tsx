import type { ReactNode } from "react"

/** Stands in a tile where its chart would be, and says why there is none. */
export function NothingToDraw({ children }: { children: ReactNode }) {
  return (
    <p className="flex h-full items-center justify-center text-center text-muted">
      {children}
    </p>
  )
}
