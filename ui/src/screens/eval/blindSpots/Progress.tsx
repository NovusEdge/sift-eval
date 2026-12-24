import { type CSSProperties, useEffect, useRef } from "react"

import { Progress as ProgressBar } from "@/components/fabricui/progress"
import { printable } from "@/lib/data/undecided"

import type { FocusRequest } from "./focusRequest"

export function Progress({
  progress,
  savedTo,
  focusRequest,
}: {
  /** Null when there is nothing to count. */
  progress: { decided: number; total: number } | null
  /** The path of the file the decisions are saved to. */
  savedTo: string
  /** Each new object moves the focus here, for when what held it is gone. */
  focusRequest: FocusRequest | null
}) {
  const wrapper = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (focusRequest?.isWanted()) wrapper.current?.focus()
  }, [focusRequest])
  const shortPath = savedTo.split(/[\\/]/).slice(-2).join("/")
  return (
    <div
      ref={wrapper}
      tabIndex={-1}
      className="flex flex-wrap items-end gap-6 rounded-sm outline-ring focus-visible:outline-2"
    >
      <div data-block="blind.progress" className="contents">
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
          <ProgressBar
            value={(progress.decided / progress.total) * 100}
            size="lg"
            // The figure's text carries the meaning.
            role="presentation"
            aria-hidden
            className="mb-1 min-w-40 flex-1"
            style={{ "--fill": "var(--color-accent)" } as CSSProperties}
          />
        )}
      </div>
      <span
        title={printable(savedTo)}
        className="ml-auto font-mono text-xs break-all text-muted"
      >
        {printable(shortPath)}
      </span>
    </div>
  )
}
