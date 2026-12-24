import { Fragment, type ReactNode, type Ref } from "react"

import { Readout } from "@/components/sift/charts/Readout"
import { TrustMark } from "@/components/sift/TrustMark"
import type { TrustWarning } from "@/lib/data/trust"
import { cn } from "@/lib/utils"

import { readoutPlace, useReadout } from "./useReadout"

export type PlotRow = {
  key: string
  label: string
  plot: ReactNode
  /** Printed at the right end of the row. */
  value?: string
  /** About `value`. */
  warning?: TrustWarning | null
  /** Names and figures for the readout. Without any, the plot's own marks have the readout. */
  details?: [name: string, figure: string][]
}

/** One row for each group: its name, a plot, and a figure. Scrolls when the rows do not fit. */
export function PlotRows({
  name,
  rows,
  axis,
  axisRef,
  minRowHeight = 32,
  onOpen,
}: {
  /** What the chart shows, for its accessible name. */
  name: string
  rows: PlotRow[]
  /** Labels spread evenly from the plot's left edge to its right one, each with a line. */
  axis?: string[]
  /** On an element as wide as the plots. Needs an `axis`. */
  axisRef?: Ref<HTMLDivElement>
  /** In pixels. */
  minRowHeight?: number
  /** Opens the trials of the row with this key. Without it the rows only have a readout. */
  onOpen?: (key: string) => void
}) {
  const { boxRef, active, readoutTarget } = useReadout()
  const activeRow = rows.find(({ key }) => key === active?.key)
  const hasWarnings = rows.some(({ warning }) => warning)

  return (
    <div
      ref={boxRef}
      role="group"
      aria-label={name}
      className="relative flex size-full min-h-0 flex-col justify-center"
    >
      {/* The padding keeps a focus outline inside the scrolling box. */}
      <ul
        className={cn(
          "-m-1 -mr-2 grid max-h-full [scrollbar-width:thin] grid-cols-[fit-content(40%)_minmax(0,1fr)_auto] gap-x-4 overflow-y-auto p-1 pr-2 font-mono text-sm",
          axis && "scroll-pb-8"
        )}
        style={{ gridAutoRows: `minmax(${minRowHeight}px, 64px)` }}
      >
        {rows.map(({ key, label, plot, value, warning, details }) => (
          <li
            key={key}
            className="relative col-span-3 grid grid-cols-subgrid items-stretch"
          >
            <span title={label} className="self-center truncate">
              {label}
            </span>
            <div className="relative flex min-w-0 items-center">
              {axis && <GridLines count={axis.length} />}
              {plot}
              {details && (
                <RowTarget
                  description={describe(label, details)}
                  onOpen={onOpen && (() => onOpen(key))}
                  {...readoutTarget(key)}
                />
              )}
            </div>
            <span className="flex items-center justify-end">
              {value}
              {hasWarnings && (
                // As wide without a mark, so that the figures of all rows line up.
                <span className="flex w-6 shrink-0">
                  {warning && <TrustMark {...warning} label={label} />}
                </span>
              )}
            </span>
          </li>
        ))}
        {axis && (
          <li
            aria-hidden
            // Sticky, because the marks have no scale without it while the rows scroll.
            className="sticky -bottom-1 z-10 col-span-3 grid h-8 grid-cols-subgrid items-center bg-surface text-xs text-muted"
          >
            <div ref={axisRef} className="col-start-2 flex justify-between">
              {axis.map((tick) => (
                <span key={tick}>{tick}</span>
              ))}
            </div>
          </li>
        )}
      </ul>
      {active && activeRow?.details && (
        <Readout
          {...readoutPlace(active)}
          className="w-max grid-cols-[1fr_auto]"
        >
          <span className="col-span-2">{activeRow.label}</span>
          {activeRow.details.map(([detail, figure]) => (
            <Fragment key={detail}>
              <span className="text-muted">{detail}</span>
              <span className="text-right">{figure}</span>
            </Fragment>
          ))}
        </Readout>
      )}
    </div>
  )
}

const describe = (label: string, details: [string, string][]) =>
  `${label}: ${details.map((detail) => detail.join(" ")).join(", ")}`

function GridLines({ count }: { count: number }) {
  return Array.from({ length: count }, (_, i) => (
    <span
      key={i}
      aria-hidden
      className="absolute inset-y-0 w-px bg-line"
      style={{ left: `${(i / (count - 1)) * 100}%` }}
    />
  ))
}

/** Lies over a row's plot: the whole plot is the target, since a dot or a short bar is small. */
function RowTarget({
  description,
  onOpen,
  ...readoutHandlers
}: {
  description: string
  onOpen?: () => void
} & ReturnType<ReturnType<typeof useReadout>["readoutTarget"]>) {
  const className =
    "absolute -inset-x-1 inset-y-0.5 rounded-sm outline-ring focus-visible:outline-2"
  if (!onOpen) {
    return (
      <span
        role="img"
        tabIndex={0}
        aria-label={description}
        className={className}
        {...readoutHandlers}
      />
    )
  }
  return (
    <button
      type="button"
      title="Open these trials"
      aria-label={`Open the trials of ${description}`}
      onClick={onOpen}
      className={`${className} cursor-pointer hover:bg-text/5`}
      {...readoutHandlers}
    />
  )
}
