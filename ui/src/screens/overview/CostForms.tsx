import { type ReactNode, useRef, useState } from "react"

import { BarAcross } from "@/components/dither-kit/bar-across"
import type { DitherColor } from "@/components/dither-kit/palette"
import { costOfPass, rateAndCost } from "@/components/sift/charts/costForms"
import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import { formatPercent } from "@/components/sift/format"
import { ConfigLogo } from "@/components/sift/ModelName"
import type { Summary, TrialListItem } from "@/lib/api"
import { type Currency, formatCost } from "@/lib/data/cost"

import { ConfigDialog } from "./ConfigDialog"
import type { ConfigFigures } from "./figures"

/** What a config's dialog needs, which a row of either form opens. */
export type DialogSources = {
  figures: ConfigFigures[]
  trials: TrialListItem[]
  summary: Summary
  series: ChartSeries[]
  currency: Currency
}

const ROW =
  "w-full cursor-pointer items-center gap-x-3 rounded-sm py-1 text-left outline-ring hover:bg-raised focus-visible:outline-2"
const PASS_COLUMNS = "grid grid-cols-[minmax(0,21ch)_4ch_minmax(0,1fr)]"
/** A narrow card has the name on a line of its own, over the two bars. */
const BAR_COLUMNS =
  "grid grid-cols-2 @min-[420px]:grid-cols-[minmax(0,20ch)_minmax(0,1fr)_minmax(0,1fr)]"
const NAME_CELL = "col-span-2 @min-[420px]:col-span-1"
const HEADING = "sticky top-0 z-10 bg-surface pb-1 text-muted"

/**
 * The cost card's two forms of bars: what one pass costs, or pass rate and cost side by
 * side. They scroll in their box, however many configs there are.
 */
export function CostForms({
  form,
  configs,
  shown,
  dialog,
}: {
  form: "pass-cost" | "bars"
  configs: string[]
  /** The trials of the card's time range. */
  shown: TrialListItem[]
  dialog: DialogSources
}) {
  // The config stays while its dialog is closed, for the closing animation.
  const [opening, setOpening] = useState({ config: "", isOpen: false })
  const openedRef = useRef<HTMLButtonElement>(null)
  const opened = dialog.figures.find(({ config }) => config === opening.config)
  const money = (usd: number) => formatCost(usd, dialog.currency)

  const open = (config: string, row: HTMLButtonElement) => {
    openedRef.current = row
    setOpening({ config, isOpen: true })
  }
  const row = (
    config: string,
    label: string,
    columns: string,
    children: ReactNode
  ) => (
    <li key={config}>
      <button
        type="button"
        title={config}
        aria-haspopup="dialog"
        aria-label={`${config}: ${label}`}
        onClick={(event) => open(config, event.currentTarget)}
        className={`${columns} ${ROW}`}
      >
        {children}
      </button>
    </li>
  )

  const perPass = form === "pass-cost" ? costOfPass(shown, configs) : null
  const bars = form === "bars" ? rateAndCost(shown, configs) : null
  const { unpriced, ungraded } = (perPass ?? bars)!
  const highest = perPass
    ? Math.max(0, ...perPass.rows.map((entry) => entry.perPass))
    : Math.max(0, ...bars!.rows.map(({ cost }) => cost))

  return (
    <div className="@container h-full min-h-0 overflow-y-auto font-mono text-xs">
      <div className="flex flex-col gap-4 @min-[640px]:flex-row">
        <div className="min-w-0 flex-1">
          {perPass && (
            <>
              <p className={HEADING}>cost per passed trial, cheapest first</p>
              <ul>
                {perPass.rows.map(({ config, rate, perPass: each }) =>
                  row(
                    config,
                    `${money(each)} a pass, ${formatPercent(rate)} passed`,
                    PASS_COLUMNS,
                    <>
                      <span className="truncate">{config}</span>
                      <span className="text-right text-muted">
                        {formatPercent(rate)}
                      </span>
                      <span className="flex min-w-0 items-center gap-2">
                        {/* The longest bar leaves room for its figure. */}
                        <span
                          className="shrink-0"
                          style={{
                            width: `calc((100% - 9ch) * ${each / (highest || 1)})`,
                          }}
                        >
                          <BarAcross share={1} color="accent" />
                        </span>
                        <span>{money(each)}</span>
                      </span>
                    </>
                  )
                )}
              </ul>
              {perPass.noPass.length > 0 && (
                <Apart title="no pass, average cost per trial">
                  {perPass.noPass.map(({ config, cost }) =>
                    row(
                      config,
                      `no pass, ${money(cost)} a trial`,
                      "flex justify-between",
                      <>
                        <span className="truncate">{config}</span>
                        <span>{money(cost)}</span>
                      </>
                    )
                  )}
                </Apart>
              )}
            </>
          )}
          {bars && (
            <>
              <div className={`${BAR_COLUMNS} gap-3 ${HEADING}`}>
                <span className={`${NAME_CELL} hidden @min-[420px]:block`}>
                  config
                </span>
                <span>pass rate</span>
                <span>cost per trial, to {money(highest)}</span>
              </div>
              <ul>
                {bars.rows.map(({ config, rate, cost }) =>
                  row(
                    config,
                    `${formatPercent(rate)} passed, ${money(cost)} a trial`,
                    BAR_COLUMNS,
                    <>
                      <span
                        className={`${NAME_CELL} flex min-w-0 items-center gap-2`}
                      >
                        {/* Held open for a config with no mark, so the names line up. */}
                        <span className="flex size-3.5 shrink-0">
                          <ConfigLogo
                            config={config}
                            trials={shown}
                            className="size-3.5"
                          />
                        </span>
                        <span className="truncate">{config}</span>
                      </span>
                      <Bar share={rate} color="silver">
                        {formatPercent(rate)}
                      </Bar>
                      <Bar share={cost / (highest || 1)} color="accent">
                        {money(cost)}
                      </Bar>
                    </>
                  )
                )}
              </ul>
            </>
          )}
        </div>
        {(unpriced.length > 0 || ungraded.length > 0) && (
          <div className="flex shrink-0 flex-col gap-3 @min-[640px]:w-52">
            {unpriced.length > 0 && (
              <Apart title="no recorded cost">
                {unpriced.map(({ config, rate }) =>
                  row(
                    config,
                    `${formatPercent(rate)} passed, no recorded cost`,
                    "flex justify-between",
                    <>
                      <span className="truncate">{config}</span>
                      <span>{formatPercent(rate)}</span>
                    </>
                  )
                )}
              </Apart>
            )}
            {ungraded.length > 0 && (
              <Apart title="nothing graded">
                {ungraded.map((config) =>
                  row(
                    config,
                    "nothing graded",
                    "flex",
                    <span className="truncate">{config}</span>
                  )
                )}
              </Apart>
            )}
          </div>
        )}
      </div>
      {opened && (
        <ConfigDialog
          key={opened.config}
          open={opening.isOpen}
          onOpenChange={(isOpen) =>
            setOpening({ config: opened.config, isOpen })
          }
          originRef={openedRef}
          figures={opened}
          trials={dialog.trials}
          summary={dialog.summary}
          series={dialog.series}
          currency={dialog.currency}
        />
      )}
    </div>
  )
}

/** Configs that the bars above cannot hold, under what they are missing. */
function Apart({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="border-t border-line pt-2 @min-[640px]:border-t-0 @min-[640px]:pt-0">
      <p className="pb-1 text-muted">{title}</p>
      <ul>{children}</ul>
    </div>
  )
}

function Bar({
  share,
  color,
  children,
}: {
  share: number
  color: DitherColor
  children: ReactNode
}) {
  return (
    <span className="flex min-w-0 items-center gap-2">
      <span className="min-w-0 flex-1">
        <BarAcross share={share} color={color} className="bg-line/50" />
      </span>
      <span className="w-[7ch] shrink-0 text-right">{children}</span>
    </span>
  )
}
