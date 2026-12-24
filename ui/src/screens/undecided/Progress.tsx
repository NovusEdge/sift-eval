import { printable } from "@/lib/data/undecided"

export function Progress({
  progress,
  openCount,
  isFiltered,
  savedTo,
}: {
  /** Null under a filter, and when there is nothing to count. */
  progress: { decided: number; total: number } | null
  openCount: number
  /** The figure needs every trial, so under a filter it is the open lines alone. */
  isFiltered: boolean
  /** The path of the file the decisions are saved to. */
  savedTo: string
}) {
  const shortPath = savedTo.split(/[\\/]/).slice(-2).join("/")
  return (
    <div className="flex flex-wrap items-end gap-6">
      <p
        aria-live="polite"
        aria-atomic
        className="flex items-baseline gap-2.5 empty:hidden"
      >
        {progress && (
          <>
            <Figure>{progress.decided}</Figure>
            <span className="font-mono text-2xl leading-12 text-muted">
              / {progress.total}
            </span>
            <span className="text-muted">decided</span>
          </>
        )}
        {isFiltered && (
          <>
            <Figure>{openCount}</Figure>
            <span className="text-muted">undecided</span>
          </>
        )}
      </p>
      {progress && (
        <div aria-hidden className="mb-1 h-2 min-w-40 flex-1 bg-line">
          <div
            className="h-full bg-primary"
            style={{ width: `${(progress.decided / progress.total) * 100}%` }}
          />
        </div>
      )}
      <span
        title={printable(savedTo)}
        className="ml-auto font-mono text-xs break-all text-muted"
      >
        {printable(shortPath)}
      </span>
    </div>
  )
}

function Figure({ children }: { children: number }) {
  return (
    <span className="text-[64px] leading-12 font-bold tracking-tighter">
      {children}
    </span>
  )
}
