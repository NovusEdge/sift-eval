import type { ReactNode } from "react"

import { FilterBar } from "./FilterBar"

type ScreenStates = {
  /** The screen's skeleton while it loads, and nothing otherwise: `loading && <Skeleton />`. */
  loading?: ReactNode
  error?: Error | null
  /** The sentence that says what is missing, or nothing when there is something to show. */
  empty?: string | false | null
  children?: ReactNode
}

export function ScreenFrame({
  title,
  showFilters = true,
  actions,
  ...states
}: ScreenStates & {
  title: string
  /** Off where no filter could change what is shown. */
  showFilters?: boolean
  /** The screen's own controls, at the right end of the header. */
  actions?: ReactNode
}) {
  return (
    <section
      aria-label={title}
      className="flex h-svh flex-col overflow-y-auto px-10 pt-7 pb-10"
    >
      <header className="mb-6 flex min-h-9 flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-medium">{title}</h1>
        <div className="flex flex-wrap items-center gap-4">
          {showFilters && <FilterBar />}
          {actions}
        </div>
      </header>
      <ScreenBody {...states} />
    </section>
  )
}

/**
 * The content, or the state that stands in for it: an error wins over loading, and loading
 * over empty. The messages centre themselves in a flex column parent.
 */
export function ScreenBody({ loading, error, empty, children }: ScreenStates) {
  if (error) {
    return (
      <div role="alert" className="m-auto max-w-lg text-center">
        <p>Could not load this screen</p>
        <p className="mt-2 font-mono text-sm text-muted">{error.message}</p>
      </div>
    )
  }
  if (loading) {
    return (
      <div role="status" aria-label="Loading">
        {loading}
      </div>
    )
  }
  if (empty) {
    return <p className="m-auto max-w-lg text-center text-muted">{empty}</p>
  }
  return children
}
