import { Maximize2 } from "lucide-react"
import { type RefObject, useMemo, useRef, useState } from "react"

import { COST_FORMS, type CostForm } from "@/components/sift/charts/costForms"
import { FormLines } from "@/components/sift/charts/FormLines"
import { averageCostIn } from "@/components/sift/charts/measure"
import {
  batchForm,
  intervalByTrial,
  PASS_RATE_FORMS,
  type PassRateForm,
  tasksForm,
  trialsForm,
} from "@/components/sift/charts/passRateForms"
import type { ChartSeries } from "@/components/sift/charts/PassRateLine"
import { ScatterDots } from "@/components/sift/charts/ScatterDots"
import { itemsInRange } from "@/components/sift/charts/timeRange"
import { ExpandingTile } from "@/components/sift/ExpandingTile"
import { shortBatchId } from "@/components/sift/format"
import { GrowingDialog } from "@/components/sift/GrowingDialog"
import {
  KeepViewControls,
  KeptViewMark,
} from "@/components/sift/KeepViewControls"
import { describeView, shownView, viewOf } from "@/components/sift/keptView"
import { NothingToDraw } from "@/components/sift/NothingToDraw"
import { SeriesPicker } from "@/components/sift/SeriesPicker"
import { SymbolButton } from "@/components/sift/SymbolButton"
import { Tile } from "@/components/sift/Tile"
import { SegmentedControl } from "@/components/sift/TimeRangeControl"
import type { Summary, TrialListItem } from "@/lib/api"
import { type CardId, useCardView } from "@/lib/cardViews"
import type { Currency } from "@/lib/data/cost"
import { isGraded } from "@/lib/data/passRate"
import { trialsOfEveryBatch } from "@/lib/data/shownBatch"
import { useFilters } from "@/lib/filters"
import { navigate } from "@/lib/route"
import { useEvalData } from "@/shell/evalData"
import { useOverviewBatch } from "@/shell/useOverviewBatch"

import { CostForms } from "./CostForms"
import { type ConfigFigures, costDots, type LastBatch } from "./figures"

type ChartTileProps = {
  trials: TrialListItem[]
  /** The configs among the trials, with their styles. */
  series: ChartSeries[]
  className?: string
}

const configsOf = (series: ChartSeries[]) => series.map(({ config }) => config)

/** The series of a view's picked configs, or null when it draws the default ones. */
const pickedSeries = (series: ChartSeries[], configs: string[] | undefined) =>
  configs ? series.filter(({ config }) => configs.includes(config)) : null

function useKeptCard(
  cardId: CardId,
  available: string[],
  defaultConfigs: string[]
) {
  const evalName = useEvalData().summary.data?.suite
  const [stored, save] = useCardView(evalName, cardId)
  const { view, isMissing } = shownView(stored, available, defaultConfigs)
  return { stored, shown: view, isMissing, save }
}

/** The form the pass rate card opens on while none is kept. */
const DEFAULT_FORM: PassRateForm = "trials"
const DEFAULT_COST_FORM: CostForm = "scatter"

/** What the card and its dialog draw from. */
function usePassRate(series: ChartSeries[]) {
  const evalTrials = useEvalData().trials.data
  const { filters } = useFilters()
  // By batch is drawn over every batch, whichever one the screen shows.
  const everyBatch = useMemo(
    () => trialsOfEveryBatch(evalTrials ?? [], filters),
    [evalTrials, filters]
  )
  const configs = configsOf(series)
  const card = useKeptCard("pass-rate", configs, configs)
  // `useCardView` takes only this card's forms.
  const form = (card.stored.form as PassRateForm | undefined) ?? DEFAULT_FORM
  const kept = { ...card, shown: { ...card.shown, form } }
  return { everyBatch, form, kept }
}

function FormSwitch({
  value,
  onChange,
}: {
  value: PassRateForm
  onChange: (form: PassRateForm) => void
}) {
  return (
    <SegmentedControl
      size="sm"
      name="Bottom axis"
      items={PASS_RATE_FORMS}
      value={value}
      onChange={onChange}
    />
  )
}

function PassRateChart({
  trials,
  everyBatch,
  series,
  picked,
  form,
  isLarge,
}: {
  trials: TrialListItem[]
  everyBatch: TrialListItem[]
  series: ChartSeries[]
  /** Undefined draws every config. */
  picked: string[] | undefined
  form: PassRateForm
  isLarge?: boolean
}) {
  const { withShownBatch } = useOverviewBatch()
  const drawn = pickedSeries(series, picked) ?? series
  const configs = configsOf(drawn)
  const lead = drawn.find(({ color }) => color === "accent")?.config
  const batches = form === "batch" ? batchForm(everyBatch, configs) : null
  const data =
    batches ??
    (form === "tasks"
      ? tasksForm(trials, configs)
      : trialsForm(trials, configs))
  const band =
    form === "trials" && lead ? intervalByTrial(trials, lead) : undefined

  if (data.lines.length === 0) {
    const missing =
      configs.length === 0
        ? "No config picked"
        : form === "batch"
          ? "No batch with a graded trial"
          : "No graded trials"
    return <NothingToDraw>{missing}</NothingToDraw>
  }
  return (
    <div className="flex size-full min-h-0 flex-col gap-2">
      <div className="min-h-0 flex-1">
        <FormLines
          data={data}
          form={form}
          series={drawn}
          band={band}
          name={`Pass rate ${PASS_RATE_FORMS.find(({ id }) => id === form)!.text}`}
          isLarge={isLarge}
          onOpen={
            batches
              ? (config, index) =>
                  navigate("/failures", {
                    filters: { config, batch: batches.batchIds[index] },
                  })
              : form === "tasks"
                ? (config, index) =>
                    navigate("/failures", {
                      filters: withShownBatch({
                        config,
                        task: data.xLabels[index],
                      }),
                    })
                : undefined
          }
        />
      </div>
      {band && band.length > 0 && (
        <p className="flex items-center gap-2 border-t border-line pt-2 text-xs text-muted">
          <span
            aria-hidden
            className="h-2.5 w-3.5 shrink-0 bg-[repeating-conic-gradient(var(--color-accent)_0_25%,transparent_0_50%)] bg-[length:4px_4px] opacity-50"
          />
          the range {lead}&apos;s figure could lie in, after each trial
        </p>
      )}
    </div>
  )
}

/**
 * The pass rate card at full size. Its form and picked configs are its own state, and start
 * from the card's each time it opens.
 */
function PassRateDialog({
  open,
  onOpenChange,
  originRef,
  trials,
  everyBatch,
  series,
  kept,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  originRef: RefObject<Element | null>
  trials: TrialListItem[]
  everyBatch: TrialListItem[]
  series: ChartSeries[]
  kept: ReturnType<typeof usePassRate>["kept"]
}) {
  const { batch, isNewest } = useOverviewBatch()
  const [form, setForm] = useState(DEFAULT_FORM)
  const [picked, setPicked] = useState<string[] | null>(null)

  // On opening, since on closing the chart would change while the dialog shrinks away.
  const [wasOpen, setWasOpen] = useState(false)
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) {
      setForm((kept.shown.form as PassRateForm | undefined) ?? DEFAULT_FORM)
      setPicked(kept.shown.configs ?? null)
    }
  }

  const configs = configsOf(series)
  const drawn = pickedSeries(series, picked ?? undefined) ?? series
  const which =
    form === "batch" || !batch
      ? "Every batch"
      : isNewest
        ? "Newest batch"
        : `Batch ${shortBatchId(batch)}`

  return (
    <GrowingDialog
      open={open}
      onOpenChange={onOpenChange}
      originRef={originRef}
      title="Pass rate"
      controls={
        <SeriesPicker
          series={series}
          picked={drawn}
          onPick={setPicked}
          trials={trials}
          isAllByDefault
        />
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <FormSwitch value={form} onChange={setForm} />
        <span className="text-xs text-muted">
          {which}, {drawn.length} {drawn.length === 1 ? "config" : "configs"}
        </span>
      </div>
      <div className="min-h-0 flex-1">
        <PassRateChart
          trials={trials}
          everyBatch={everyBatch}
          series={series}
          picked={picked ?? undefined}
          form={form}
          isLarge
        />
      </div>
      <footer className="flex justify-end empty:hidden">
        <KeepViewControls
          card={kept}
          current={viewOf({ form, configs: configsOf(drawn) }, configs)}
          onReset={() => {
            setForm(DEFAULT_FORM)
            setPicked(null)
          }}
        />
      </footer>
    </GrowingDialog>
  )
}

/**
 * The way into the pass rate dialog while the tile it opens from is pruned: a button that
 * the table puts in its pass rate header.
 */
export function PassRateExpand({
  trials,
  series,
}: ChartTileProps & { leadLastBatch: LastBatch | null }) {
  const buttonRef = useRef<HTMLButtonElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const { everyBatch, kept } = usePassRate(series)
  return (
    <>
      <SymbolButton
        ref={buttonRef}
        size="small"
        label="Expand Pass rate"
        className="ml-1 align-middle"
        onClick={() => setIsOpen(true)}
      >
        <Maximize2 />
      </SymbolButton>
      <PassRateDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={buttonRef}
        trials={trials}
        everyBatch={everyBatch}
        series={series}
        kept={kept}
      />
    </>
  )
}

export function PassRateTile({ trials, series, className }: ChartTileProps) {
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const { everyBatch, form, kept } = usePassRate(series)

  return (
    <Tile
      data-block="overview.trend"
      ref={tileRef}
      title="Pass rate"
      onExpand={() => setIsOpen(true)}
      actions={
        <>
          <KeptViewMark
            label={describeView(kept.shown, kept.isMissing, DEFAULT_FORM)}
          />
          <FormSwitch
            value={form}
            onChange={(next) => kept.save({ ...kept.stored, form: next })}
          />
        </>
      }
      className={className}
    >
      <PassRateChart
        trials={trials}
        everyBatch={everyBatch}
        series={series}
        picked={kept.shown.configs}
        form={form}
      />
      <PassRateDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        trials={trials}
        everyBatch={everyBatch}
        series={series}
        kept={kept}
      />
    </Tile>
  )
}

export function CostTile({
  trials,
  series,
  figures,
  summary,
  threshold,
  currency,
  className,
}: ChartTileProps & {
  figures: ConfigFigures[]
  summary: Summary
  /** A share: 5 points is 0.05. */
  threshold: number
  currency: Currency
}) {
  const costMeasure = {
    ...averageCostIn(currency),
    name: "cost per trial",
  }
  const dotsOf = (shown: TrialListItem[]) =>
    costDots(shown, series, summary, threshold)
  const noDots = trials.every(({ cost_usd }) => cost_usd === null)
    ? "No config has a recorded cost, so there is nothing to plot against."
    : "No graded trials with a recorded cost"
  const configs = configsOf(series)
  const card = useKeptCard("pass-rate-cost", configs, configs)
  // `useCardView` takes only this card's forms.
  const form = (card.stored.form as CostForm | undefined) ?? DEFAULT_COST_FORM
  const kept = { ...card, shown: { ...card.shown, form } }
  const { withShownBatch } = useOverviewBatch()
  const [dialogConfigs, setDialogConfigs] = useState<string[] | null>(null)
  const [dialogForm, setDialogForm] = useState<CostForm>(DEFAULT_COST_FORM)
  const dialogSeries =
    pickedSeries(series, dialogConfigs ?? undefined) ?? series
  const sources = { figures, trials, summary, series, currency }
  return (
    <ExpandingTile
      data-block="overview.cost-scatter"
      title="Pass rate against cost"
      trials={trials}
      nothingToDraw={!trials.some(isGraded) && "No graded trials"}
      className={className}
      actions={
        <KeptViewMark
          label={describeView(kept.shown, kept.isMissing, DEFAULT_COST_FORM)}
        />
      }
      keptRange={kept.shown.range}
      onExpand={() => {
        setDialogConfigs(kept.shown.configs ?? null)
        setDialogForm(form)
      }}
      controlsOf={(range, setRange) => (
        <>
          <KeepViewControls
            card={kept}
            current={viewOf(
              { form: dialogForm, configs: configsOf(dialogSeries), range },
              configs
            )}
            onReset={() => {
              setDialogForm(DEFAULT_COST_FORM)
              setDialogConfigs(null)
              setRange("all")
            }}
          />
          <SeriesPicker
            series={series}
            picked={dialogSeries}
            onPick={setDialogConfigs}
            trials={itemsInRange(trials, range, (trial) => trial.started_at)}
            isAllByDefault
          />
        </>
      )}
      chartOf={(shown, { isExpanded, rangeFilter }) => {
        const picked = isExpanded
          ? (dialogConfigs ?? undefined)
          : kept.shown.configs
        const drawnForm = isExpanded ? dialogForm : form
        const drawn = pickedSeries(series, picked) ?? series
        const dots = dotsOf(shown).filter(
          ({ config }) => !picked || picked.includes(config)
        )
        return (
          <div className="flex size-full min-h-0 flex-col gap-3">
            {/* In the body and not the header, which has no room beside the title. */}
            <div className="self-start">
              <SegmentedControl
                size="sm"
                name="Cost chart form"
                items={COST_FORMS}
                value={drawnForm}
                onChange={(next) =>
                  isExpanded
                    ? setDialogForm(next)
                    : kept.save({ ...kept.stored, form: next })
                }
              />
            </div>
            <div className="min-h-0 flex-1">
              {picked?.length === 0 ? (
                <NothingToDraw>No config picked</NothingToDraw>
              ) : drawnForm !== "scatter" ? (
                <CostForms
                  form={drawnForm}
                  configs={configsOf(drawn)}
                  shown={shown}
                  dialog={sources}
                />
              ) : dots.length === 0 ? (
                <NothingToDraw>{noDots}</NothingToDraw>
              ) : (
                <ScatterDots
                  dots={dots}
                  trials={shown}
                  xMeasure={costMeasure}
                  hasAxes
                  onDotClick={(config) =>
                    navigate("/failures", {
                      filters: withShownBatch({ config, ...rangeFilter }),
                    })
                  }
                />
              )}
            </div>
          </div>
        )
      }}
    />
  )
}
