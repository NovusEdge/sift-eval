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

/** A screen's header and body. An error wins over loading, and loading over empty. */
export function ScreenFrame({
  title,
  showFilters = true,
  ...states
}: ScreenStates & {
  title: string
  /** Off where no filter could change what is shown. */
  showFilters?: boolean
}) {
  return (
    <section
      aria-label={title}
      className="flex h-svh flex-col overflow-y-auto px-10 pt-7 pb-10"
    >
      <header className="mb-6 flex min-h-9 flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-medium">{title}</h1>
        {showFilters && <FilterBar />}
      </header>
      <ScreenBody {...states} />
    </section>
  )
}

function ScreenBody({ loading, error, empty, children }: ScreenStates) {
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
