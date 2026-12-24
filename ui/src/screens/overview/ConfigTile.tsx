import { type ComponentProps, type MouseEvent, useRef, useState } from "react"

import { ChangeArrow } from "@/components/sift/ChangeArrow"
import { Cost } from "@/components/sift/Cost"
import {
  batchLabel,
  formatDay,
  formatPercent,
  gradingErrors,
  withoutGrade,
} from "@/components/sift/format"
import { SplitBar } from "@/components/sift/SplitBar"
import { Tile } from "@/components/sift/Tile"
import { TrustMark } from "@/components/sift/TrustMark"
import type { Batch } from "@/lib/data/batches"
import type { Currency } from "@/lib/data/cost"
import { cn } from "@/lib/utils"

import { ConfigDialog, type ConfigDialogData } from "./ConfigDialog"
import type { ConfigFigures, LastBatch } from "./figures"

/** The tile with its dialog, which a click anywhere off a control opens. */
export function ExpandingConfigTile({
  className,
  ...data
}: ConfigDialogData & { className?: string }) {
  const tileRef = useRef<HTMLElement>(null)
  const expandRef = useRef<HTMLButtonElement>(null)
  const [isOpen, setIsOpen] = useState(false)

  function openFromTile(event: MouseEvent<HTMLDivElement>) {
    const target = event.target as Element
    // React also reports clicks in the dialog and in a trust mark's popover here, though
    // both are drawn elsewhere.
    const isInTile = event.currentTarget.contains(target)
    if (!isInTile || target.closest("a, button")) return
    // A drag that selects text in the tile ends in a click too.
    if (window.getSelection()?.toString()) return
    // The dialog returns focus to where it was when it opened.
    expandRef.current?.focus({ preventScroll: true })
    setIsOpen(true)
  }

  return (
    <div className="contents" onClick={openFromTile}>
      <ConfigTile
        ref={tileRef}
        figures={data.figures}
        currency={data.currency}
        expandRef={expandRef}
        onExpand={() => setIsOpen(true)}
        className={cn("cursor-pointer hover:border-muted", className)}
      />
      <ConfigDialog
        {...data}
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
      />
    </div>
  )
}

export function ConfigTile({
  figures,
  currency,
  className,
  ref,
  onExpand,
  expandRef,
}: {
  figures: ConfigFigures
  currency: Currency
  className?: string
} & Pick<ComponentProps<typeof Tile>, "ref" | "onExpand" | "expandRef">) {
  const { config, averageCostUsd, passRate, warning, lastBatch } = figures
  const { passed, undecided, failed, errored, ungraded } = figures
  const graded = passed + undecided + failed
  const meaning = passRate
    ? `pass rate over ${graded} graded ${graded === 1 ? "trial" : "trials"}`
    : "pass rate: no graded trials"

  return (
    <Tile
      ref={ref}
      onExpand={onExpand}
      expandRef={expandRef}
      title={config}
      isName
      actions={<Cost usd={averageCostUsd} {...currency} />}
      className={className}
    >
      <div className="@container relative mb-1 flex h-12 items-baseline gap-2.5">
        <p title={meaning} className="flex items-baseline gap-2.5">
          <span className="sr-only">{meaning}: </span>
          <span className="text-[64px] leading-12 font-bold tracking-tighter">
            {passRate ? Math.round(passRate.rate * 100) : "–"}
          </span>
          {passRate && (
            <span className="text-2xl leading-12 font-light text-muted">%</span>
          )}
        </p>
        {warning && (
          <span className="self-end">
            <TrustMark {...warning} label="pass rate" />
          </span>
        )}
        {/* Beside the figure, so the tile's height is left for the bars and their names. */}
        <div className="ml-auto min-w-0 self-end text-right font-mono text-xs text-muted">
          {errored > 0 && <p className="truncate">{gradingErrors(errored)}</p>}
          {ungraded > 0 && <p className="truncate">{withoutGrade(ungraded)}</p>}
          {lastBatch && <LastBatchLines lastBatch={lastBatch} />}
        </div>
      </div>
      <SplitBar
        passed={passed}
        undecided={undecided}
        failed={failed}
        range={passRate ?? undefined}
        isLabelled
      />
    </Tile>
  )
}

/** Two lines, because one is wider than the room beside a three-digit figure. */
function LastBatchLines({ lastBatch }: { lastBatch: LastBatch }) {
  const { rate, previousRate, batch, previous } = lastBatch
  const { rateWarning, changeWarning } = lastBatch
  return (
    <>
      {/* Too narrow a tile keeps the change and drops what it is a change of. */}
      <p className="flex items-center justify-end @max-[250px]:hidden">
        <span
          title={`last graded batch: ${batchName(batch)}, against ${batchName(previous)}`}
          className="whitespace-nowrap"
        >
          last batch {formatPercent(rate)}
        </span>
        {rateWarning && <TrustMark {...rateWarning} label="last batch" />}
      </p>
      <p className="flex items-center justify-end">
        <ChangeArrow rate={rate} previousRate={previousRate} />
        {changeWarning && <TrustMark {...changeWarning} label="change" />}
      </p>
    </>
  )
}

const batchName = ({ id, startedAt }: Batch) =>
  `${formatDay(startedAt)}, ${batchLabel(id)}`
