import { ChangeArrow } from "@/components/sift/ChangeArrow"
import { Cost } from "@/components/sift/Cost"
import { batchLabel, formatDay } from "@/components/sift/format"
import { SplitBar } from "@/components/sift/SplitBar"
import { Tile } from "@/components/sift/Tile"
import { TrustMark } from "@/components/sift/TrustMark"
import type { Batch } from "@/lib/data/batches"
import type { Currency } from "@/lib/data/cost"

import type { ConfigFigures, LatestChange } from "./figures"

export function ConfigTile({
  figures,
  currency,
  className,
}: {
  figures: ConfigFigures
  currency: Currency
  className?: string
}) {
  const { config, averageCostUsd, passRate, change, warning } = figures
  const { passed, undecided, failed } = figures
  const trustMark = warning && (
    <span className="self-end">
      <TrustMark
        reasons={warning.reasons}
        shakyTrials={warning.shakyTrials || undefined}
      />
    </span>
  )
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
      <div className="flex flex-col gap-2">
        <div className="flex h-14 items-baseline gap-2.5">
          <p title={meaning} className="flex items-baseline gap-2.5">
            <span className="sr-only">{meaning}: </span>
            <span className="text-[64px] leading-14 font-bold tracking-tighter">
              {passRate ? Math.round(passRate.rate * 100) : "–"}
            </span>
            {passRate && (
              <span className="text-2xl font-light text-muted">%</span>
            )}
          </p>
          {warning?.about === "rate" && trustMark}
          {change && <Change change={change} />}
          {warning?.about === "change" && trustMark}
        </div>
        <SplitBar
          passed={passed}
          undecided={undecided}
          failed={failed}
          range={passRate ?? undefined}
        />
      </div>
    </Tile>
  )
}

/** Says which batch it is about, unless the large figure is that batch alone. */
function Change({ change }: { change: LatestChange }) {
  const { rate, previousRate, batch, previous, isWholeFigure } = change
  const batches = `${batchName(batch)} against ${batchName(previous)}`
  return (
    <span className="flex flex-col self-end">
      <ChangeArrow rate={rate} previousRate={previousRate} />
      {!isWholeFigure && (
        <span
          title={batches}
          className="font-mono text-xs whitespace-nowrap text-muted"
        >
          last batch
        </span>
      )}
    </span>
  )
}

const batchName = ({ id, startedAt }: Batch) =>
  `${formatDay(startedAt)}, ${batchLabel(id)}`
