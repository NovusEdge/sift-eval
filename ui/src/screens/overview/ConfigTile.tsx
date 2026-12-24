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

import type { ConfigFigures, LastBatch } from "./figures"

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
  const { passed, undecided, failed, errored, ungraded } = figures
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
        {(errored > 0 || ungraded > 0) && (
          // At the top it can reach over the warning mark, which leaves too little room for
          // one line. Under 240px it would reach the figure's digits, so there it wraps.
          <div className="ml-auto self-end text-right font-mono text-xs text-muted @min-[240px]:absolute @min-[240px]:top-0 @min-[240px]:right-0">
            {errored > 0 && <p>{gradingErrors(errored)}</p>}
            {ungraded > 0 && <p>{withoutGrade(ungraded)}</p>}
          </div>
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
  const { rate, previousRate, batch, previous } = lastBatch
  const { rateWarning, changeWarning } = lastBatch
  return (
    <>
      <span
        title={`last graded batch: ${batchName(batch)}, against ${batchName(previous)}`}
        className="font-mono text-xs whitespace-nowrap text-muted"
      >
        last batch {formatPercent(rate)}
      </span>
      {rateWarning && <TrustMark {...rateWarning} label="last batch" />}
      <span className="ml-2 inline-flex items-center">
        <ChangeArrow rate={rate} previousRate={previousRate} />
        {changeWarning && <TrustMark {...changeWarning} label="change" />}
      </span>
    </>
  )
}

const batchName = ({ id, startedAt }: Batch) =>
  `${formatDay(startedAt)}, ${batchLabel(id)}`
