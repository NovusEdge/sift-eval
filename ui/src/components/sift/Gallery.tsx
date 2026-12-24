import { Plus, Undo2 } from "lucide-react"
import { type ReactNode, useRef, useState } from "react"

import type { TrialListItem } from "@/lib/api"
import { groupByBatch, previousBatch } from "@/lib/data/batches"
import { consistencyByConfig } from "@/lib/data/consistency"
import { averageCost } from "@/lib/data/cost"
import {
  isGraded,
  isShaky,
  passRateRange,
  shakyTrialIds,
  suitePassRate,
} from "@/lib/data/passRate"
import { passRateSeries, type SeriesPoint } from "@/lib/data/series"
import { trustReasons } from "@/lib/data/trust"
import { fixtureSummary, fixtureTrials } from "@/lib/fixtures"
import { EvalDataContext } from "@/shell/evalData"

import { ChangeArrow } from "./ChangeArrow"
import { ChartDialog } from "./ChartDialog"
import { CheckIcon } from "./CheckIcon"
import { CheckBars } from "./charts/CheckBars"
import { ConsistencyBars } from "./charts/ConsistencyBars"
import { Lanes } from "./charts/Lanes"
import { averageCostIn, type Measure, PASS_RATE } from "./charts/measure"
import { type ChartSeries, PassRateLine } from "./charts/PassRateLine"
import { type ScatterDot, ScatterDots } from "./charts/ScatterDots"
import { itemsInRange, type TimeRangeId } from "./charts/timeRange"
import { Cost } from "./Cost"
import { LineChartDialog } from "./LineChartDialog"
import { SplitBar } from "./SplitBar"
import { SymbolButton } from "./SymbolButton"
import { Tag } from "./Tag"
import { Tile } from "./Tile"
import { TrustMark } from "./TrustMark"
import { VerdictMark } from "./VerdictMark"

const DOLLARS = { symbol: "$", rate: 1 }

const SERIES: ChartSeries[] = [
  { config: "careful", color: "accent" },
  { config: "default", color: "silver" },
  { config: "fast", color: "grey", isDotted: true },
]

const summary = fixtureSummary()
const trials = fixtureTrials()
const batches = groupByBatch(trials)
const fixturePoints = passRateSeries(trials)
/** What a trial's hover card reads, which in the app comes from App. */
const evalData = {
  summary: { data: summary, error: null, loading: false },
  trials: { data: trials, error: null, loading: false },
}

/**
 * Batches five days apart. The fixtures hold three, too few for the time ranges, and no
 * config that joins late (careful), skips a batch (default) or stops (fast).
 */
const longHistory: SeriesPoint[] = Array.from({ length: 24 }, (_, i) => {
  const configs: SeriesPoint["configs"] = {}
  const wave = Math.sin(i * 1.7) * 0.04
  if (i >= 3) configs.careful = { rate: 0.5 + i * 0.012 + wave, trials: 24 }
  // Ends on the reference line's label, which has to stay readable there.
  if (i % 5 !== 2) {
    configs.default = { rate: 0.5 + i * 0.006 + wave / 2, trials: 24 }
  }
  if (i <= 20) configs.fast = { rate: 0.52 - i * 0.006 - wave, trials: 24 }
  return {
    batchId: `sample-${i}`,
    startedAt: new Date(Date.UTC(2026, 7, 28 + i * 5)).toISOString(),
    configs,
  }
})

const costHistory: SeriesPoint[] = longHistory.map((point, i) => ({
  ...point,
  configs: {
    careful: { rate: 2.4 + Math.sin(i * 1.7) * 0.5, trials: 24 },
    fast: { rate: 0.6 + i * 0.01, trials: 24 },
  },
}))

/** Three labels that would cover each other near the middle, and two at the floor. */
const closeDots: ScatterDot[] = [
  { config: "careful", color: "accent", x: 0.41, y: 0.75, trials: 24 },
  { config: "default", color: "silver", x: 0.4, y: 0.72, trials: 24 },
  { config: "patient", color: "cyan", x: 0.38, y: 0.7, trials: 24 },
  { config: "fast", color: "grey", x: 0.06, y: 0, trials: 24 },
  { config: "hasty", color: "pink", x: 0.09, y: 0.02, trials: 24 },
]

/** Names too long for a narrow tile, on either side of their dots. No trial counts. */
const longNames: ScatterDot[] = [
  {
    config: "careful-with-extended-thinking",
    color: "accent",
    x: 0.42,
    y: 0.8,
  },
  { config: "default-with-repository-map", color: "silver", x: 0.2, y: 0.6 },
  { config: "fast", color: "grey", x: 0.06, y: 0.3 },
]

/**
 * Groups by task: one colour, close together, and some with too few trials to rely on. The
 * middle of the cluster has no room for every label.
 */
const taskDots: ScatterDot[] = (
  [
    ["add-cli-flag", 0.21, 0.52, 8],
    ["fix-race", 0.22, 0.55, 8],
    ["rename-module", 0.2, 0.5, 8],
    ["parse-dates", 0.23, 0.5, 8],
    ["cache-layer", 0.19, 0.54, 2],
    ["retry-policy", 0.24, 0.53, 8],
    ["split-config", 0.215, 0.47, 8],
    ["port-to-async", 0.4, 1, 1],
    ["drop-python-38", 0.05, 0, 1],
  ] as const
).map(([config, x, y, graded]) => ({
  config,
  color: "silver",
  x,
  y,
  trials: graded,
  warning:
    graded < 3
      ? { reasons: [{ reason: "few-trials", count: graded }] }
      : undefined,
}))

/** Consistency bars at 0, 1 and all tasks, and rows that ran different numbers of them. */
const edgeConsistency = consistencyByConfig(
  [
    { config_slug: "all-of-60", tasks: 60, verdicts: ["pass", "pass"] },
    { config_slug: "none-of-60", tasks: 60, verdicts: ["fail", "fail"] },
    { config_slug: "sometimes-60", tasks: 60, verdicts: ["pass", "fail"] },
    { config_slug: "one-task", tasks: 1, verdicts: ["pass", "pass"] },
  ].flatMap(({ config_slug, tasks, verdicts }) =>
    Array.from({ length: tasks }, (_, task) =>
      verdicts.map((verdict) => ({
        ...trials[0],
        config_slug,
        task: `task-with-a-longer-name-${task + 1}`,
        verdict: verdict as TrialListItem["verdict"],
      }))
    ).flat()
  )
)

/** Every shared unit on one page, from the fixtures. Open it at /gallery.html. */
export function Gallery() {
  return (
    <main className="mx-auto flex max-w-[1160px] flex-col gap-10 p-10 text-sm">
      <Section title="VerdictMark">
        {([18, 10] as const).map((size) => (
          <div key={size} className="flex items-center gap-2">
            <VerdictMark size={size} verdict="fail" />
            <VerdictMark size={size} verdict="uncertain" />
            <VerdictMark size={size} verdict="pass" />
            <VerdictMark size={size} verdict="error" />
            <VerdictMark size={size} verdict="ungraded" />
          </div>
        ))}
        <ClickableMarks />
      </Section>

      <Section title="ChangeArrow">
        <ChangeArrow rate={0.73} previousRate={0.69} />
        <ChangeArrow rate={0.53} previousRate={0.59} />
        <ChangeArrow rate={0.604} previousRate={0.6} />
        <ChangeArrow rate={0.6} previousRate={null} />
      </Section>

      <Section title="TrustMark, Cost, Tag, SymbolButton">
        <TrustMark
          reasons={trustReasons(trials, summary)}
          shakyTrials={
            trials.filter((trial) => isShaky(trial, shakyTrialIds(summary)))
              .length
          }
        />
        <Cost usd={0.3} {...DOLLARS} />
        <Cost usd={0.3} symbol="€" rate={0.9} />
        <Cost usd={null} {...DOLLARS} />
        <Tag>bugfix</Tag>
        <Tag>python</Tag>
        <SymbolButton label="Undo">
          <Undo2 />
        </SymbolButton>
        <SymbolButton label="Add chart" size="small">
          <Plus />
        </SymbolButton>
      </Section>

      <Section title="CheckIcon">
        {[
          "command",
          "test_truth",
          "diff_guard",
          "output",
          "trajectory",
          "decision_model",
          "ael",
          "my_own_checker",
        ].map((type) => (
          <CheckIcon key={type} type={type} />
        ))}
      </Section>

      <Section title="SplitBar">
        <div className="flex w-80 flex-col gap-4">
          <SplitBar passed={73} undecided={10} failed={17} />
          <SplitBar
            passed={60}
            undecided={13}
            failed={27}
            range={{ low: 0.55, high: 0.75 }}
          />
          <SplitBar passed={8} undecided={0} failed={0} />
          <SplitBar passed={0} undecided={0} failed={0} />
        </div>
      </Section>

      <Section title="Tile, one per config">
        {SERIES.map(({ config }) => (
          <ConfigTile key={config} config={config} />
        ))}
      </Section>

      <Section title="Lanes and LineChartDialog">
        <ExpandableChart title="Pass rate" points={fixturePoints} />
        <ExpandableChart title="Pass rate, long history" points={longHistory} />
        <ExpandableChart
          title="Average cost"
          points={costHistory}
          measure={averageCostIn(DOLLARS)}
        />
      </Section>

      <Section title="PassRateLine">
        <Tile title="With the previous batch" className="h-80 w-[528px]">
          <PassRateLine
            points={longHistory}
            series={SERIES}
            reference={{ rate: 0.67, label: "careful, previous batch 67%" }}
          />
        </Tile>
      </Section>

      <Section title="ScatterDots, ConsistencyBars, CheckBars and ChartDialog">
        <ExpandableTrialsChart
          title="Pass rate against cost"
          chartOf={(shown, isExpanded, onOpen) => (
            <ScatterDots
              dots={costDots(shown)}
              xMeasure={averageCostIn(DOLLARS)}
              hasAxes={isExpanded}
              onDotClick={onOpen}
            />
          )}
        />
        <Tile title="Close values" className="h-72 w-[348px]">
          <ScatterDots dots={closeDots} xMeasure={averageCostIn(DOLLARS)} />
        </Tile>
        <Tile title="Long names" className="h-72 w-56">
          <ScatterDots dots={longNames} xMeasure={averageCostIn(DOLLARS)} />
        </Tile>
        <ExpandableTrialsChart
          title="By task, some with few trials"
          chartOf={(_, isExpanded, onOpen) => (
            <ScatterDots
              dots={taskDots}
              xMeasure={averageCostIn(DOLLARS)}
              hasAxes={isExpanded}
              onDotClick={onOpen}
            />
          )}
        />
        <ExpandableTrialsChart
          title="Consistency"
          chartOf={(shown, isExpanded, onOpen) => (
            <ConsistencyBars
              rows={consistencyByConfig(shown)}
              isExpanded={isExpanded}
              show="passes"
              leadConfig="careful"
              onSegmentClick={(...clicked) => onOpen(clicked.join(", "))}
            />
          )}
        />
        <ExpandableTrialsChart
          title="Failures, not clickable"
          chartOf={(shown, isExpanded) => (
            <ConsistencyBars
              rows={consistencyByConfig(shown)}
              isExpanded={isExpanded}
              show="failures"
            />
          )}
        />
        {[false, true].map((isExpanded) => (
          <div key={String(isExpanded)} className="w-[640px]">
            <ConsistencyBars
              rows={edgeConsistency}
              isExpanded={isExpanded}
              show="passes"
              leadConfig="all-of-60"
              onSegmentClick={() => {}}
            />
          </div>
        ))}
        <ExpandableCheckBars />
      </Section>
    </main>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-base font-medium">{title}</h1>
      <div className="flex flex-wrap items-center gap-6">{children}</div>
    </section>
  )
}

function ClickableMarks() {
  const [opened, setOpened] = useState("nothing opened")
  return (
    <div className="flex items-center gap-2">
      {(["fail", "uncertain", "pass"] as const).map((verdict, i) => (
        <VerdictMark
          key={verdict}
          verdict={verdict}
          subject={`trial ${i + 1}`}
          onClick={() => setOpened(`opened trial ${i + 1}`)}
          // One tab stop; a real grid adds the arrow keys.
          tabIndex={i === 0 ? 0 : -1}
        />
      ))}
      <span className="text-xs text-muted">{opened}</span>
    </div>
  )
}

function ConfigTile({ config }: { config: string }) {
  const latest = batches[batches.length - 1]
  const own = latest.trials.filter((trial) => trial.config_slug === config)
  const previous = previousBatch(batches, latest.id, config)
  const range = passRateRange(own, shakyTrialIds(summary))
  const count = (verdict: TrialListItem["verdict"]) =>
    own.filter((trial) => trial.verdict === verdict).length
  if (!range) return null
  return (
    <Tile
      title={config}
      isName
      actions={<Cost usd={averageCost(own)} {...DOLLARS} />}
      className="w-[348px] px-6 py-4"
    >
      <div className="flex flex-col gap-2">
        <div className="flex items-baseline gap-2.5">
          <span className="text-[64px] leading-14 font-bold tracking-tight">
            {Math.round(range.rate * 100)}
          </span>
          <span className="text-2xl font-light text-muted">%</span>
          <ChangeArrow
            rate={range.rate}
            previousRate={previous && suitePassRate(previous.trials)}
          />
          <span className="self-center">
            <TrustMark reasons={trustReasons(own, summary)} label="pass rate" />
          </span>
        </div>
        <SplitBar
          passed={count("pass")}
          undecided={count("uncertain")}
          failed={count("fail")}
          range={range}
        />
      </div>
    </Tile>
  )
}

function ExpandableChart({
  title,
  points,
  measure = PASS_RATE,
}: {
  title: string
  points: SeriesPoint[]
  measure?: Measure
}) {
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [clicked, setClicked] = useState("no point clicked")
  const lanes = (shown: SeriesPoint[], showsAll: boolean) => (
    <Lanes
      name={title}
      points={shown}
      series={SERIES}
      measure={measure}
      trials={trials}
      summary={summary}
      showsAll={showsAll}
    />
  )
  return (
    <Tile
      ref={tileRef}
      title={title}
      onExpand={() => setIsOpen(true)}
      actions={<span className="text-xs text-muted">{clicked}</span>}
      className="h-80 w-[528px]"
    >
      {lanes(points, false)}
      <EvalDataContext value={evalData}>
        <LineChartDialog
          open={isOpen}
          onOpenChange={setIsOpen}
          originRef={tileRef}
          title={title}
          points={points}
          series={SERIES}
          trials={trials}
          measure={measure}
          lanes={(shown) => lanes(shown, true)}
          onPointClick={(config, index) =>
            setClicked(`${config}, ${points[index].batchId}`)
          }
        />
      </EvalDataContext>
    </Tile>
  )
}

/** A chart computed from trials: the tile shows all of them, the dialog those in range. */
function ExpandableTrialsChart({
  title,
  chartOf,
}: {
  title: string
  chartOf: (
    shown: TrialListItem[],
    isExpanded: boolean,
    onOpen: (clicked: string) => void
  ) => ReactNode
}) {
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [rangeId, setRangeId] = useState<TimeRangeId>("all")
  const [clicked, setClicked] = useState("")
  return (
    <Tile
      ref={tileRef}
      title={title}
      onExpand={() => setIsOpen(true)}
      actions={<span className="text-xs text-muted">{clicked}</span>}
      className="h-72 w-[348px]"
    >
      {chartOf(trials, false, setClicked)}
      <ChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title={title}
        range={{ value: rangeId, onChange: setRangeId }}
      >
        {chartOf(
          itemsInRange(trials, rangeId, (trial) => trial.started_at),
          true,
          setClicked
        )}
      </ChartDialog>
    </Tile>
  )
}

function ExpandableCheckBars() {
  const tileRef = useRef<HTMLElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [clicked, setClicked] = useState("")
  const bars = (
    <CheckBars
      checks={checkCounts()}
      note="over all trials"
      onBarClick={setClicked}
      clickLabel={({ name }) => `Show the name ${name}`}
    />
  )
  return (
    <Tile
      ref={tileRef}
      title="By check"
      onExpand={() => setIsOpen(true)}
      actions={<span className="text-xs text-muted">{clicked}</span>}
      className="w-[348px]"
    >
      {bars}
      <ChartDialog
        open={isOpen}
        onOpenChange={setIsOpen}
        originRef={tileRef}
        title="By check"
      >
        {bars}
      </ChartDialog>
    </Tile>
  )
}

function costDots(shown: TrialListItem[]): ScatterDot[] {
  return SERIES.flatMap(({ config, color }) => {
    const own = shown.filter(
      (trial) => trial.config_slug === config && isGraded(trial)
    )
    const rate = suitePassRate(own)
    const cost = averageCost(own)
    if (rate === null || cost === null) return []
    return [{ config, color, x: cost, y: rate, trials: own.length }]
  })
}

function checkCounts() {
  const totals = new Map<string, { fail: number; uncertain: number }>()
  for (const { checks } of Object.values(summary.configs)) {
    for (const [name, { fail, uncertain }] of Object.entries(checks)) {
      const total = totals.get(name) ?? { fail: 0, uncertain: 0 }
      totals.set(name, {
        fail: total.fail + fail,
        uncertain: total.uncertain + uncertain,
      })
    }
  }
  return [...totals]
    .map(([name, total]) => ({ name, ...total }))
    .sort((a, b) => b.fail + b.uncertain - (a.fail + a.uncertain))
}
