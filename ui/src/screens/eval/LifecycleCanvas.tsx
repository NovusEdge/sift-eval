import {
  Background,
  type Edge,
  Handle,
  MarkerType,
  type Node,
  type NodeChangeset,
  type NodeProps,
  Panel,
  Position,
  ReactFlow,
  useNodesInitialized,
  useReactFlow,
} from "@xyflow/react"
import {
  Bot,
  ChevronRight,
  Gavel,
  ListTodo,
  Maximize2,
  Minimize2,
  Minus,
  Plus,
  Scan,
  SlidersHorizontal,
  Undo2,
} from "lucide-react"
import {
  type ReactNode,
  useCallback,
  useEffect,
  useEffectEvent,
  useMemo,
  useRef,
  useState,
} from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { withoutGrade } from "@/components/sift/format"
import {
  ToolRail,
  ToolRailButton,
  ToolRailSeparator,
} from "@/components/sift/ToolRail"
import type { TaskDefinition, TrialListItem } from "@/lib/api"
import { Link } from "@/lib/route"
import { useStoredText } from "@/lib/settings"

import { CheckCard, Results } from "./CheckCard"
import {
  type ChainCheck,
  type CheckResults,
  runCounts,
  verdictResults,
} from "./checkResults"
import { movedStagesStore } from "./movedStages"
import { highestTopAcross, type Side, stepSides } from "./stageSides"

type TasksNode = Node<{ tasks: TaskDefinition[]; onOpen: () => void }, "tasks">
type ConfigsNode = Node<{ configs: string[] }, "configs">
/** `trials` is null until the trials have loaded, and stays so if they fail to. */
type TrialsData = { trials: TrialListItem[] | null; isLoading: boolean }
type RunNode = Node<TrialsData, "run">
type CheckNode = Node<
  { check: ChainCheck; isLoading: boolean; hasCounts: boolean },
  "check"
>
type VerdictNode = Node<TrialsData, "verdict">
type BlindSpotsNode = Node<{ toDecide: number }, "blindSpots">
type LifecycleNode =
  TasksNode | ConfigsNode | RunNode | CheckNode | VerdictNode | BlindSpotsNode

// React Flow builds its node renderers again whenever this object is a new one.
const NODE_TYPES = {
  tasks: TasksStage,
  configs: ConfigsStage,
  run: RunStage,
  check: CheckStage,
  verdict: VerdictStage,
  blindSpots: BlindSpotsPill,
}

const STAGE_WIDTH = 208
const GAP = 64
const COLUMN = STAGE_WIDTH + GAP
/** How far the two inputs sit above and below the row of stages they feed. */
const INPUT_OFFSET = 128
/** The names an input lists before it counts the rest, which keeps its height known. */
const MOST_NAMES = 4

// React Flow's own description offers selecting, arrow keys and delete, all off here.
const ARIA_LABELS = {
  "node.a11yDescription.default": "Drag with a pointer to move this stage.",
}

const ARROW = { type: MarkerType.ArrowClosed, color: "var(--color-muted)" }
/**
 * From a required check to the verdict: up, over every stage between them, and down.
 * A step line between two tops runs `offset` above the higher of them.
 */
const settlesLine = (offset: number) => ({
  type: "smoothstep",
  pathOptions: { offset, borderRadius: 12 },
  labelStyle: { fill: "var(--color-fail)", fontSize: 12 },
  labelBgPadding: [8, 4] as [number, number],
  style: { stroke: "var(--color-fail)", strokeDasharray: "4 4" },
  markerEnd: { type: MarkerType.ArrowClosed, color: "var(--color-fail)" },
})
/** How far above the highest stage in their way those lines run. */
const SETTLES_CLEARANCE = 36

const BLIND_SPOTS_ID = "blind spots"
/** From the run stage's bottom edge to the middle of the blind spots pill. */
const BLIND_SPOTS_DROP = 56

/** Of a check with two lines of counts, so that the checks' cards share their edges. */
const CHECK_HEIGHT = 296

/**
 * What a trial goes through, left to right: the tasks and configs it is drawn from, the
 * agent's run, the grader's checks in run order, and the verdict. Drag the canvas to pan,
 * scroll to zoom, drag a stage to move it. Where the stages are put is kept per eval; how
 * they are connected is the eval's, and cannot be changed here.
 */
export function LifecycleCanvas({
  evalName,
  tasks,
  configs,
  checks,
  trials,
  isLoadingTrials,
  isLoadingCounts,
  hasCounts,
  toDecide,
  onOpenTasks,
}: {
  evalName: string
  tasks: TaskDefinition[]
  configs: string[]
  checks: ChainCheck[]
  /** The trials the filters let through, or null until they have loaded. */
  trials: TrialListItem[] | null
  isLoadingTrials: boolean
  isLoadingCounts: boolean
  /** The summary is there and is about the grader shown. */
  hasCounts: boolean
  /** Behaviours without a decision, or null until known. */
  toDecide: number | null
  onOpenTasks: () => void
}) {
  const store = movedStagesStore(evalName)
  const savedText = useStoredText(store.text)
  const [moved, setMoved] = useState(store.read)
  const [shownText, setShownText] = useState(savedText)
  // The settings file can bring other places while the canvas is open.
  if (savedText !== shownText) {
    setShownText(savedText)
    setMoved(store.read())
  }
  const [measured, setMeasured] = useState<Record<string, Node["measured"]>>({})
  const hasMoved = Object.keys(moved).length > 0
  const [isFull, setIsFull] = useState(false)

  const nodes = useMemo<LifecycleNode[]>(() => {
    const at = (column: number, y = 0) => ({ x: column * COLUMN, y })
    const verdicts = trials && verdictResults(trials)
    const trialsData = { trials, isLoading: isLoadingTrials }
    const stages: LifecycleNode[] = [
      {
        id: "tasks",
        type: "tasks",
        ariaLabel: `Tasks, ${tasks.length}`,
        position: at(0, -INPUT_OFFSET),
        data: { tasks, onOpen: onOpenTasks },
      },
      {
        id: "configs",
        type: "configs",
        ariaLabel: `Configs, ${configs.length}`,
        position: at(0, INPUT_OFFSET),
        data: { configs },
      },
      {
        id: "run",
        type: "run",
        ariaLabel: trials
          ? `Agent run, ${trials.length} ${trials.length === 1 ? "trial" : "trials"}`
          : "Agent run",
        position: at(1),
        data: trialsData,
      },
      ...checks.map((check, index): CheckNode => ({
        id: checkId(check),
        type: "check",
        ariaLabel: `Check ${check.name}${failedOf(check.results)}`,
        position: at(2 + index),
        data: { check, isLoading: isLoadingCounts, hasCounts },
      })),
      {
        id: "verdict",
        type: "verdict",
        ariaLabel: `Verdict${failedOf(verdicts)}`,
        position: at(2 + checks.length),
        data: trialsData,
      },
    ]
    const placed = stages.map((stage) => ({
      ...stage,
      position: moved[stage.id] ?? stage.position,
      // A new node object without its size is hidden and measured again, and a drag
      // that runs in between misplaces it.
      measured: measured[stage.id],
    }))
    const run = placed.find(({ id }) => id === "run")
    if (!toDecide || !run) return placed
    const runHeight = run.measured?.height ?? CHECK_HEIGHT
    // Placed from the run stage and never dragged, so no arrangement holds a place for it.
    const pill: BlindSpotsNode = {
      id: BLIND_SPOTS_ID,
      type: "blindSpots",
      position: {
        x: run.position.x,
        y: run.position.y + runHeight / 2 + BLIND_SPOTS_DROP,
      },
      data: { toDecide },
      measured: measured[BLIND_SPOTS_ID],
      draggable: false,
      // Its link is the one tab stop.
      focusable: false,
      // React Flow turns the pointer off for a node that can be neither dragged nor selected.
      style: { pointerEvents: "all" },
    }
    return [...placed, pill]
  }, [
    tasks,
    configs,
    checks,
    trials,
    isLoadingTrials,
    isLoadingCounts,
    hasCounts,
    toDecide,
    onOpenTasks,
    moved,
    measured,
  ])

  // React Flow reports sizes and drags and leaves keeping them to its caller.
  function followChanges(changes: NodeChangeset<LifecycleNode>) {
    const sized = changes
      .getByType("dimensions")
      .flatMap(({ id, dimensions }) =>
        dimensions ? [[id, dimensions] as const] : []
      )
    if (sized.length > 0) {
      setMeasured((before) => ({ ...before, ...Object.fromEntries(sized) }))
    }
    const dragged = changes
      .getByType("position")
      .flatMap(({ id, position }) =>
        position ? [[id, position] as const] : []
      )
    if (dragged.length === 0) return
    setMoved((before) => ({ ...before, ...Object.fromEntries(dragged) }))
  }

  function putBack() {
    if (!hasMoved) return
    setMoved({})
    store.write({})
  }

  // From the stages' places, so a line follows a stage that is dragged.
  const edges = useMemo<Edge[]>(() => {
    const boxes = new Map(nodes.map((stage) => [stage.id, boxOf(stage)]))
    const boxAt = (id: string) => boxes.get(id) ?? NO_BOX

    const row = ["run", ...checks.map(checkId), "verdict"]
    const step = (source: string, target: string): Edge => {
      const [from, to] = [boxAt(source), boxAt(target)]
      const [leaves, arrives] = stepSides(to.x - from.x, to.y - from.y)
      return {
        id: `${source} ${target}`,
        source,
        sourceHandle: handleId("source", leaves),
        target,
        targetHandle: handleId("target", arrives),
        markerEnd: ARROW,
      }
    }

    const required = checks.filter((check) => check.required).map(checkId)
    const verdict = boxAt("verdict")
    const ends = [...required.map(boxAt), verdict].map(({ x }) => x)
    // One level for every required check, so their runs to the verdict lie on one line.
    const runY =
      highestTopAcross(
        [...boxes.values()],
        Math.min(...ends),
        Math.max(...ends)
      ) - SETTLES_CLEARANCE

    const toBlindSpots: Edge[] = boxes.has(BLIND_SPOTS_ID)
      ? [
          {
            id: `run ${BLIND_SPOTS_ID}`,
            source: "run",
            sourceHandle: handleId("source", "bottom"),
            target: BLIND_SPOTS_ID,
            targetHandle: handleId("target", "top"),
            type: "straight",
            style: { stroke: "var(--color-undecided)", strokeDasharray: "4 4" },
          },
        ]
      : []

    return [
      ...toBlindSpots,
      step("tasks", "run"),
      step("configs", "run"),
      ...row.slice(1).map((target, index) => step(row[index], target)),
      ...required.map((source, index): Edge => ({
        id: `${source} settles`,
        source,
        sourceHandle: handleId("source", "top"),
        target: "verdict",
        targetHandle: handleId("target", "top"),
        ...settlesLine(Math.min(boxAt(source).top, verdict.top) - runY),
        // The lines share their run to the verdict, so one of them says it for all.
        label:
          index === required.length - 1
            ? "a fail settles the verdict"
            : undefined,
      })),
    ]
  }, [checks, nodes])

  return (
    // Full screen is a fixed box and not the browser's own: the tasks drawer and the page's
    // dialogs are drawn outside this element, and the browser would hide them.
    <div className={isFull ? "fixed inset-0 z-30 bg-background" : "size-full"}>
      <ReactFlow
        aria-label="What a trial goes through, from the tasks to the verdict"
        nodes={nodes}
        edges={edges}
        nodeTypes={NODE_TYPES}
        // A node's y is its middle, so stages of different heights share a centre line.
        nodeOrigin={[0, 0.5]}
        fitView
        fitViewOptions={FIT_VIEW}
        minZoom={0.3}
        maxZoom={1.5}
        onNodesChange={followChanges}
        onNodeDragStop={(_event, _stage, dragged) =>
          // From the stages themselves: `moved` can be one change behind here.
          store.write({ ...moved, ...positionsOf(dragged) })
        }
        nodesConnectable={false}
        elementsSelectable={false}
        edgesFocusable={false}
        ariaLabelConfig={ARIA_LABELS}
        // Its default, Space, is cancelled for the whole window, drawer included.
        panActivationKeyCode={null}
        proOptions={{ hideAttribution: true }}
      >
        <Background gap={24} />
        <Panel position="center-left" className="m-4">
          <CanvasTools
            hasMoved={hasMoved}
            onPutBack={putBack}
            isFull={isFull}
            onFullChange={setIsFull}
          />
        </Panel>
      </ReactFlow>
    </div>
  )
}

const checkId = ({ name }: { name: string }) => `check ${name}`

const positionsOf = (stages: LifecycleNode[]) =>
  Object.fromEntries(stages.map(({ id, position }) => [id, position]))

const failedOf = (results: CheckResults | null) =>
  results ? `, ${results.failed} failed of ${results.ran}` : ""

const NO_BOX = { x: 0, y: 0, left: 0, right: 0, top: 0 }

/**
 * Where a stage is, with `x` and `y` its middle. Its position's x is its left edge and the y
 * its middle, as `nodeOrigin` on the canvas sets. Before it is measured it counts as a check.
 */
/** The tool rail's width with its margins: the first stage starts to the right of it. */
const TOOLS_WIDTH = 80

// Below 0.7 the counts are too small to read, so in a narrow window the end of the row is
// a drag away.
const FIT_VIEW = {
  padding: { top: "4%", right: "4%", bottom: "4%", left: `${TOOLS_WIDTH}px` },
  minZoom: 0.7,
  maxZoom: 1,
} as const

/** The canvas's buttons: zoom, fit, put the stages back, and full screen. */
function CanvasTools({
  hasMoved,
  onPutBack,
  isFull,
  onFullChange: onChange,
}: {
  hasMoved: boolean
  onPutBack: () => void
  isFull: boolean
  onFullChange: (isFull: boolean) => void
}) {
  const flow = useReactFlow()
  const { zoomIn, zoomOut } = flow
  const fit = useCallback(async () => {
    await flow.fitView(FIT_VIEW)
    // A row too wide for the window is centred, which puts its first stage under the
    // tools. The row is read from the left, so it starts there and its end is cut instead.
    const { x, y, zoom } = flow.getViewport()
    const left = flow.getNodesBounds(flow.getNodes()).x * zoom + x
    if (left < TOOLS_WIDTH) {
      void flow.setViewport({ x: x + TOOLS_WIDTH - left, y, zoom })
    }
  }, [flow])
  const areStagesMeasured = useNodesInitialized()
  // A stage that appears later, such as the blind spots pill, is unmeasured for a moment and
  // flips `areStagesMeasured`. Fitting again then would drop the reader's pan and zoom.
  const fittedAtFull = useRef<boolean>(null)
  useEffect(() => {
    if (!areStagesMeasured || fittedAtFull.current === isFull) return
    // A frame later, when the canvas has its new size.
    const frame = requestAnimationFrame(() => {
      fittedAtFull.current = isFull
      void fit()
    })
    return () => cancelAnimationFrame(frame)
  }, [isFull, areStagesMeasured, fit])

  const onEscape = useEffectEvent((event: KeyboardEvent) => {
    // A drawer or dialog on top takes its own Escape first. Not `defaultPrevented`: a tool's
    // tooltip prevents it too, and the canvas would then need a second Escape.
    const isDialogOpen = document.querySelector(
      '[role="dialog"]:not([data-closed])'
    )
    if (event.key === "Escape" && !isDialogOpen) onChange(false)
  })
  useEffect(() => {
    if (!isFull) return
    // Capture, because an open tooltip stops the event before it bubbles to the window.
    window.addEventListener("keydown", onEscape, true)
    return () => window.removeEventListener("keydown", onEscape, true)
  }, [isFull])

  return (
    <ToolRail label="Canvas tools">
      <ToolRailButton label="Zoom in" onClick={() => void zoomIn()}>
        <Plus />
      </ToolRailButton>
      <ToolRailButton label="Zoom out" onClick={() => void zoomOut()}>
        <Minus />
      </ToolRailButton>
      <ToolRailButton label="Fit to the window" onClick={() => void fit()}>
        <Scan />
      </ToolRailButton>
      <ToolRailSeparator />
      {/* Always there: unmounting it on click would drop keyboard focus. */}
      <ToolRailButton
        label="Put the stages back"
        aria-disabled={!hasMoved}
        onClick={onPutBack}
      >
        <Undo2 />
      </ToolRailButton>
      <ToolRailSeparator />
      <ToolRailButton
        label={isFull ? "Leave full screen" : "Full screen"}
        shortcut={isFull ? "Esc" : undefined}
        onClick={() => onChange(!isFull)}
      >
        {isFull ? <Minimize2 /> : <Maximize2 />}
      </ToolRailButton>
    </ToolRail>
  )
}

function boxOf({ position, measured }: LifecycleNode) {
  const width = measured?.width ?? STAGE_WIDTH
  const height = measured?.height ?? CHECK_HEIGHT
  return {
    x: position.x + width / 2,
    y: position.y,
    left: position.x,
    right: position.x + width,
    top: position.y - height / 2,
  }
}

const POSITION_OF: Record<Side, Position> = {
  top: Position.Top,
  right: Position.Right,
  bottom: Position.Bottom,
  left: Position.Left,
}
const SIDES = Object.keys(POSITION_OF) as Side[]

const handleId = (type: "source" | "target", side: Side) => `${type} ${side}`

/** A point on each side for a line to leave by and one to arrive at; the lines choose. */
function SideHandles() {
  return SIDES.flatMap((side) =>
    (["source", "target"] as const).map((type) => (
      <Handle
        key={handleId(type, side)}
        id={handleId(type, side)}
        type={type}
        position={POSITION_OF[side]}
        isConnectable={false}
        className="size-0 min-h-0 min-w-0 border-0 bg-transparent"
      />
    ))
  )
}

function Stage({
  icon,
  title,
  count,
  children,
}: {
  icon: ReactNode
  title: string
  count?: number
  children: ReactNode
}) {
  return (
    <div
      style={{ width: STAGE_WIDTH }}
      className="relative flex flex-col gap-4 rounded-xl border border-line bg-surface p-4 text-sm"
    >
      <div className="flex items-center justify-between text-muted [&_svg]:size-4">
        {icon}
        {count !== undefined && <span className="font-mono">{count}</span>}
      </div>
      <h3 className="text-base">{title}</h3>
      {children}
    </div>
  )
}

function Names({ names }: { names: string[] }) {
  const shown = names.slice(0, MOST_NAMES)
  const more = names.length - shown.length
  return (
    <ul className="flex flex-col gap-1 font-mono text-muted">
      {shown.map((name) => (
        <li key={name} title={name} className="truncate">
          {name}
        </li>
      ))}
      {more > 0 && <li>+{more} more</li>}
    </ul>
  )
}

function TasksStage({ data: { tasks, onOpen } }: NodeProps<TasksNode>) {
  return (
    <>
      <Stage icon={<ListTodo />} title="Tasks" count={tasks.length}>
        <Names names={tasks.map(({ name }) => name)} />
        <span className="flex items-center gap-1 text-xs text-muted">
          Prompts and tags <ChevronRight aria-hidden className="size-3" />
        </span>
        {/* Over the whole card, which holds a heading and a list and so cannot be a button. */}
        <button
          type="button"
          aria-label={`Open the ${tasks.length} tasks`}
          onClick={onOpen}
          className="absolute inset-0 cursor-pointer rounded-[inherit] outline-ring hover:bg-text/5 focus-visible:outline-2"
        />
      </Stage>
      <SideHandles />
    </>
  )
}

function ConfigsStage({ data: { configs } }: NodeProps<ConfigsNode>) {
  return (
    <>
      <Stage
        icon={<SlidersHorizontal />}
        title="Configs"
        count={configs.length}
      >
        <Names names={configs} />
      </Stage>
      <SideHandles />
    </>
  )
}

const FIGURE = "text-[64px] leading-14 font-bold tracking-tight"

function RunStage({ data: { trials, isLoading } }: NodeProps<RunNode>) {
  const run = trials && runCounts(trials)
  return (
    <>
      <Stage icon={<Bot />} title="Agent run">
        {run ? (
          <>
            <p className="flex flex-wrap items-baseline gap-x-2.5">
              <span className={FIGURE}>{run.trials}</span>
              <span className="font-mono text-muted">
                {run.trials === 1 ? "trial" : "trials"}
              </span>
            </p>
            <ul className="flex flex-col gap-1 font-mono text-xs text-muted">
              {run.agentErrors > 0 && (
                <li title="Trials where the agent's run ended in an error">
                  {run.agentErrors} agent{" "}
                  {run.agentErrors === 1 ? "error" : "errors"}
                </li>
              )}
              {run.infraErrors > 0 && (
                <li title="Trials that could not be run, which get no grade">
                  {run.infraErrors} infra{" "}
                  {run.infraErrors === 1 ? "error" : "errors"}
                </li>
              )}
            </ul>
          </>
        ) : (
          isLoading && (
            <Skeleton shape="block" height={56} className="rounded-lg" />
          )
        )}
      </Stage>
      <SideHandles />
    </>
  )
}

function BlindSpotsPill({ data: { toDecide } }: NodeProps<BlindSpotsNode>) {
  return (
    <>
      <div style={{ width: STAGE_WIDTH }} className="flex justify-center">
        <Link
          to="/eval/blind-spots"
          // Without `nopan` a press on the link starts to pan the canvas.
          className="nopan cursor-pointer rounded-full border border-undecided bg-surface px-3 py-1 text-xs whitespace-nowrap text-text outline-ring hover:bg-raised focus-visible:outline-2"
        >
          {toDecide} {toDecide === 1 ? "behaviour" : "behaviours"} no check
          reads <span aria-hidden>→</span>
        </Link>
      </div>
      <SideHandles />
    </>
  )
}

function CheckStage({ data }: NodeProps<CheckNode>) {
  return (
    <>
      <div
        style={{ width: STAGE_WIDTH, minHeight: CHECK_HEIGHT }}
        className="flex flex-col *:flex-1"
      >
        <CheckCard {...data} />
      </div>
      <SideHandles />
    </>
  )
}

function VerdictStage({ data: { trials, isLoading } }: NodeProps<VerdictNode>) {
  const verdicts = trials && verdictResults(trials)
  return (
    <>
      <Stage icon={<Gavel />} title="Verdict">
        {verdicts ? (
          <>
            <Results results={verdicts} ranMeaning="Graded trials" />
            {verdicts.ungraded > 0 && (
              <p className="font-mono text-xs text-muted">
                {withoutGrade(verdicts.ungraded)}
              </p>
            )}
          </>
        ) : (
          isLoading && (
            <Skeleton shape="block" height={118} className="rounded-lg" />
          )
        )}
      </Stage>
      <SideHandles />
    </>
  )
}
