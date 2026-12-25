import {
  ChartColumnDecreasing,
  ChartLine,
  ChartScatter,
  CircleDot,
  Grid3x3,
  GripHorizontal,
  type LucideIcon,
  Radar,
  SquareSplitHorizontal,
} from "lucide-react"
import { type ReactNode, type RefObject, useId, useState } from "react"

import { GrowingDialog } from "@/components/sift/GrowingDialog"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

import {
  CHART_TYPE_NAMES,
  CHART_TYPES,
  type ChartDefinition,
  type ChartType,
  GROUPINGS,
  MEASURE_NAMES,
  MEASURES,
  unavailableReason,
  withFittingType,
  withType,
} from "./chartDefinition"
import type { DashboardData } from "./ChartView"
import { TilePreview, tileTitle } from "./DashboardTile"
import type { TileContent } from "./savedDashboards"

/** The choice of tile that has a measure, a grouping and a type to choose. */
const CHART = "chart"

const NEW_CHART: ChartDefinition = {
  type: "bar",
  measure: "pass-rate",
  grouping: "config",
}

const TYPE_ICONS: Record<ChartType, LucideIcon> = {
  line: ChartLine,
  bar: ChartColumnDecreasing,
  range: CircleDot,
  scatter: ChartScatter,
  strip: GripHorizontal,
  split: SquareSplitHorizontal,
  grid: Grid3x3,
  radar: Radar,
}

/** The dialog that makes a tile, or changes the chart of one. */
export function ChartBuilder({
  open,
  onOpenChange,
  originRef,
  editedChart,
  data,
  onSave,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** What it grows from: the tile that is edited, or the control that adds one. */
  originRef: RefObject<Element | null>
  /** Null for a new tile. */
  editedChart: ChartDefinition | null
  data: DashboardData
  onSave: (content: TileContent) => void
}) {
  return (
    <GrowingDialog
      open={open}
      onOpenChange={onOpenChange}
      originRef={originRef}
      title={editedChart ? "Edit chart" : "New tile"}
    >
      <BuilderForm
        editedChart={editedChart}
        data={data}
        onSave={(content) => {
          onSave(content)
          onOpenChange(false)
        }}
      />
    </GrowingDialog>
  )
}

/** Its draft starts anew with each opening, because the dialog mounts it then. */
function BuilderForm({
  editedChart,
  data,
  onSave,
}: {
  editedChart: ChartDefinition | null
  data: DashboardData
  onSave: (content: TileContent) => void
}) {
  const [chart, setChart] = useState(editedChart ?? NEW_CHART)
  const [tileName, setTileName] = useState(CHART)
  const fixedTiles = new Map<string, TileContent>([
    ["consistency", { kind: "consistency" }],
    ...data.configs.map((config): [string, TileContent] => [
      `config ${config}`,
      { kind: "config", config },
    ]),
  ])
  const content = fixedTiles.get(tileName) ?? { kind: "chart", chart }
  // Without trials to show, a config's preview is only a sentence and does not name it.
  const showsOwnName =
    content.kind === "config" &&
    data.figures.some(({ config }) => config === content.config)

  return (
    <form
      className="grid min-h-0 flex-1 grid-cols-[320px_minmax(0,1fr)] gap-8"
      onSubmit={(event) => {
        event.preventDefault()
        onSave(content)
      }}
    >
      <div className="flex min-h-0 flex-col gap-4">
        <div className="flex min-h-0 flex-1 [scrollbar-width:thin] flex-col gap-1 overflow-y-auto p-1">
          {!editedChart && (
            <div className="mb-4">
              <Choice
                label="Tile"
                options={[CHART, ...fixedTiles.keys()]}
                value={tileName}
                onChange={setTileName}
              />
            </div>
          )}
          {content.kind === "chart" && (
            <ChartChoices chart={chart} onChange={setChart} />
          )}
        </div>
        <Button type="submit" size="lg" className="ml-1 self-start px-4">
          {editedChart ? "Save chart" : "Add tile"}
        </Button>
      </div>
      <section
        aria-label="Preview"
        className="flex min-h-0 min-w-0 flex-col gap-4 rounded-xl border border-line p-6"
      >
        {/* A screen reader still needs it there, since the preview below is inert. */}
        <div role="status" className={cn(showsOwnName && "sr-only")}>
          <h3 className="text-muted">{tileTitle(content)}</h3>
        </div>
        {/* Inert: a click on a mark would leave the screen and lose the draft. */}
        <div inert className="min-h-0 flex-1">
          <TilePreview content={content} data={data} />
        </div>
      </section>
    </form>
  )
}

function ChartChoices({
  chart,
  onChange: setChart,
}: {
  chart: ChartDefinition
  onChange: (chart: ChartDefinition) => void
}) {
  const { type, measure, grouping, secondMeasure, secondGrouping } = chart
  return (
    <>
      <Choice
        label={type === "scatter" ? "Measure (up)" : "Measure"}
        options={MEASURES}
        nameOf={(id) => MEASURE_NAMES[id]}
        value={measure}
        onChange={(id) => setChart(withFittingType({ ...chart, measure: id }))}
        reasonAgainst={(id) =>
          unavailableReason({ type: "bar", measure: id, grouping })
        }
      />
      {type === "scatter" && (
        <Choice
          label="Measure (across)"
          options={MEASURES}
          nameOf={(id) => MEASURE_NAMES[id]}
          value={secondMeasure}
          onChange={(id) => setChart({ ...chart, secondMeasure: id })}
          reasonAgainst={(id) =>
            unavailableReason({ ...chart, secondMeasure: id })
          }
        />
      )}
      <Choice
        label={type === "grid" ? "Group by (rows)" : "Group by"}
        options={GROUPINGS}
        value={grouping}
        onChange={(id) => setChart(withFittingType({ ...chart, grouping: id }))}
        reasonAgainst={(id) =>
          unavailableReason({ type: "bar", measure, grouping: id })
        }
      />
      {type === "grid" && (
        <Choice
          label="Group by (columns)"
          options={GROUPINGS}
          value={secondGrouping}
          onChange={(id) => setChart({ ...chart, secondGrouping: id })}
          reasonAgainst={(id) =>
            unavailableReason({ ...chart, secondGrouping: id })
          }
        />
      )}
      <Choice
        label="Chart"
        options={CHART_TYPES}
        nameOf={(id) => CHART_TYPE_NAMES[id]}
        iconOf={(id) => TYPE_ICONS[id]}
        value={type}
        onChange={(id) => setChart(withType(chart, id))}
        reasonAgainst={(id) => unavailableReason(withType(chart, id))}
      />
    </>
  )
}

/**
 * One choice out of a few. An option the data cannot fill can be focused, so that its reason
 * can be read, but not chosen.
 */
function Choice<T extends string>({
  label,
  options,
  nameOf = (id) => id,
  iconOf,
  value,
  onChange,
  reasonAgainst,
}: {
  label: string
  options: readonly T[]
  nameOf?: (option: T) => string
  iconOf?: (option: T) => LucideIcon
  value: T | undefined
  onChange: (option: T) => void
  /** Why an option cannot be chosen, or null when it can. Without it all of them can. */
  reasonAgainst?: (option: T) => string | null
}) {
  const id = useId()
  const [focused, setFocused] = useState<T | null>(null)
  const [hovered, setHovered] = useState<T | null>(null)
  const pointedAt = hovered ?? focused
  const reason = pointedAt && reasonAgainst?.(pointedAt)

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-muted">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <Option
            key={option}
            group={id}
            name={nameOf(option)}
            Icon={iconOf?.(option)}
            isChosen={option === value}
            reasonAgainst={reasonAgainst?.(option) ?? null}
            onChoose={() => onChange(option)}
            onFocusChange={(isFocused) => setFocused(isFocused ? option : null)}
            onHoverChange={(isHovered) => setHovered(isHovered ? option : null)}
          />
        ))}
      </div>
      {/* Its height stays without a reason, so that pointing at an option moves nothing. */}
      {reasonAgainst && <p className="min-h-8 text-xs text-muted">{reason}</p>}
    </fieldset>
  )
}

function Option({
  group,
  name,
  Icon,
  isChosen,
  reasonAgainst,
  onChoose,
  onFocusChange,
  onHoverChange,
}: {
  group: string
  name: string
  Icon?: LucideIcon
  isChosen: boolean
  reasonAgainst: string | null
  onChoose: () => void
  onFocusChange: (isFocused: boolean) => void
  onHoverChange: (isHovered: boolean) => void
}): ReactNode {
  return (
    <label
      title={reasonAgainst ?? name}
      onPointerEnter={() => onHoverChange(true)}
      onPointerLeave={() => onHoverChange(false)}
      className={cn(
        "flex cursor-pointer items-center gap-2 rounded-lg border border-line px-2.5 py-1.5 outline-ring has-focus-visible:outline-2",
        isChosen && "border-accent bg-raised",
        reasonAgainst && "cursor-not-allowed border-dashed text-muted"
      )}
    >
      <input
        type="radio"
        name={group}
        checked={isChosen}
        aria-disabled={reasonAgainst !== null}
        aria-label={
          reasonAgainst ? `${name}, not available: ${reasonAgainst}` : name
        }
        // A controlled radio goes back to unchecked when nothing changes here.
        onChange={() => !reasonAgainst && onChoose()}
        onFocus={() => onFocusChange(true)}
        onBlur={() => onFocusChange(false)}
        className="sr-only"
      />
      {Icon && <Icon aria-hidden className="size-4" />}
      {name}
    </label>
  )
}
