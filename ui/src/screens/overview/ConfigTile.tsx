import { ChangeArrow } from "@/components/sift/ChangeArrow"
import { Cost } from "@/components/sift/Cost"
import {
  batchLabel,
  formatDay,
  formatPercent,
  gradingErrors,
  withoutGrade,
} from "@/components/sift/format"
import { ConfigLogo } from "@/components/sift/ModelName"
import { SplitBar } from "@/components/sift/SplitBar"
import { Tile } from "@/components/sift/Tile"
import { TrustMark } from "@/components/sift/TrustMark"
import { pickable } from "@/composer/pickable"
import { countPick } from "@/composer/picks"
import type { TrialListItem } from "@/lib/api"
import type { Batch } from "@/lib/data/batches"

import type { ConfigFigures, LastBatch } from "./figures"

export function ConfigTile({
  figures,
  trials,
  className,
}: {
  figures: ConfigFigures
  /** The trials the filters select, of any config. */
  trials: TrialListItem[]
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
      titleMark={
        <>
          <ConfigLogo
            config={config}
            trials={trials}
            className="mr-2 inline-block align-middle"
          />
          {config}
        </>
      }
      isName
      actions={<Cost usd={averageCostUsd} />}
      {...pickable(`config:${config}`, () =>
        countPick("config", config, { failed, warning })
      )}
      className={className}
    >
      <div className="@container relative mb-1 flex h-12 items-baseline gap-2.5">
        <p title={meaning} className="flex items-baseline gap-2.5">
          <span className="sr-only">{meaning}: </span>
          <span className="text-[64px] leading-12 font-bold tracking-tight">
            {passRate ? Math.round(passRate.rate * 100) : "?"}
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

const batchName = ({ id, name, startedAt }: Batch) =>
  name
    ? `${name}, ${formatDay(startedAt)}`
    : `${formatDay(startedAt)}, ${batchLabel(id)}`
