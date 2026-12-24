import { printable } from "@/lib/data/undecided"

export function Progress({
  progress,
  savedTo,
}: {
  /** Null when there is nothing to count. */
  progress: { decided: number; total: number } | null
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
            <span className="text-[64px] leading-12 font-bold tracking-tighter">
              {progress.decided}
            </span>
            <span className="font-mono text-2xl leading-12 text-muted">
              / {progress.total}
            </span>
            <span className="text-muted">decided</span>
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
