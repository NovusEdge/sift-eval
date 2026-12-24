import { ChangeArrow } from "@/components/sift/ChangeArrow"
import { Cost } from "@/components/sift/Cost"
import { batchLabel, formatDay, formatPercent } from "@/components/sift/format"
import { SplitBar } from "@/components/sift/SplitBar"
import { Tile } from "@/components/sift/Tile"
import { TrustMark } from "@/components/sift/TrustMark"
import type { Batch } from "@/lib/data/batches"
import type { Currency } from "@/lib/data/cost"

import type { ConfigFigures, LastBatch, Warning } from "./figures"

export function ConfigTile({
  figures,
  currency,
  className,
}: {
  figures: ConfigFigures
  currency: Currency
  className?: string
}) {
  const { config, averageCostUsd, passRate, warning, lastBatch } = figures
  const { passed, undecided, failed } = figures
  const graded = passed + undecided + failed
  const meaning = passRate
    ? `pass rate over ${graded} graded ${graded === 1 ? "trial" : "trials"}`
    : "pass rate: no graded trials"

  return (
    <Tile
      title={config}
      isName
      actions={<Cost usd={averageCostUsd} {...currency} />}
      className={className}
    >
      <div className="mb-1 flex h-12 items-baseline gap-2.5">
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
            <WarningMark warning={warning} />
          </span>
        )}
      </div>
      {/* The height stays without a last batch, so the bars of all tiles line up. */}
      <div className="mb-1 flex h-6 items-center">
        {lastBatch && <LastBatchLine lastBatch={lastBatch} />}
      </div>
      <SplitBar
        passed={passed}
        undecided={undecided}
        failed={failed}
        range={passRate ?? undefined}
      />
    </Tile>
  )
}

function LastBatchLine({ lastBatch }: { lastBatch: LastBatch }) {
  const { rate, previousRate, batch, previous, warning } = lastBatch
  return (
    <>
      <span
        title={`last graded batch: ${batchName(batch)}, against ${batchName(previous)}`}
        className="mr-2 font-mono text-xs whitespace-nowrap text-muted"
      >
        last batch {formatPercent(rate)}
      </span>
      <ChangeArrow rate={rate} previousRate={previousRate} />
      {warning && <WarningMark warning={warning} />}
    </>
  )
}

function WarningMark({ warning }: { warning: Warning }) {
  return (
    <TrustMark
      reasons={warning.reasons}
      shakyTrials={warning.shakyTrials || undefined}
    />
  )
}

const batchName = ({ id, startedAt }: Batch) =>
  `${formatDay(startedAt)}, ${batchLabel(id)}`
