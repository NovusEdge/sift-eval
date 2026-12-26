import {
  Background,
  type Edge,
  type EdgeChangeset,
  MarkerType,
  type Node,
  type NodeChangeset,
  Panel,
  ReactFlow,
  useNodesInitialized,
  useReactFlow,
} from "@xyflow/react"
import { Maximize2, Minimize2, Minus, Plus, Scan, Undo2 } from "lucide-react"
import {
  useCallback,
  useEffect,
  useEffectEvent,
  useMemo,
  useRef,
  useState,
} from "react"

import {
  ToolRail,
  ToolRailButton,
  ToolRailSeparator,
} from "@/components/sift/ToolRail"
import type { TaskDefinition, TrialListItem } from "@/lib/api"
import { useStoredText } from "@/lib/settings"

import {
  addLink,
  isCardId,
  moveCards,
  removeCards,
  removeLinks,
} from "./canvas/canvasDoc"
import type { useCanvasFile } from "./canvas/canvasFile"
import {
  ARROW,
  drawableLinks,
  sketchEdges,
  type SketchNode,
  sketchNodes,
} from "./canvas/sketchNodes"
import { type CheckNode, NODE_TYPES, type StageNode } from "./canvas/stageNodes"
import {
  type ChainCheck,
  type CheckResults,
  verdictResults,
} from "./checkResults"
import { movedStagesStore } from "./movedStages"
import { handleId, highestTopAcross, stepSides } from "./stageSides"

type LifecycleNode = StageNode | SketchNode

/** The width of a `CanvasCard`. */
const STAGE_WIDTH = 232
const GAP = 64
const COLUMN = STAGE_WIDTH + GAP
/** How far the two inputs sit above and below the row of stages they feed. */
const INPUT_OFFSET = 168
// React Flow takes away its own focus outline from a node that can be selected.
const NODE_CLASS = "rounded-xl outline-ring focus-visible:outline-2"

const ARIA_LABELS = {
  "node.a11yDescription.default":
    "Press Enter or Space to select, then use the arrow keys to move. Delete removes a card you added.",
}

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

/** What a node counts as before it is measured. */
const UNMEASURED_HEIGHT = 160

/**
 * What a trial goes through, left to right: the tasks and configs it is drawn from, the
 * agent's run, the grader's checks in run order, and the verdict. Drag the canvas to pan,
 * scroll to zoom, drag a stage to move it. Where the stages are put is kept per eval; how
 * they are connected is the eval's, and cannot be changed here. The cards and links a person
 * adds are kept in the eval's canvas file, and may end on a stage.
 */
export function LifecycleCanvas({
  evalName,
  canvas,
  tasks,
  configs,
  checks,
  trials,
  isLoadingTrials,
  isLoadingCounts,
  hasCounts,
  isTasksOpen,
  onOpenTasks,
}: {
  evalName: string
  canvas: ReturnType<typeof useCanvasFile>
  tasks: TaskDefinition[]
  configs: string[]
  checks: ChainCheck[]
  /** The trials the filters let through, or null until they have loaded. */
  trials: TrialListItem[] | null
  isLoadingTrials: boolean
  isLoadingCounts: boolean
  /** The summary is there and is about the grader shown. */
  hasCounts: boolean
  isTasksOpen: boolean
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
  const [selected, setSelected] = useState<ReadonlySet<string>>(
    new Set<string>()
  )
  const hasMoved = Object.keys(moved).length > 0
  const [isFull, setIsFull] = useState(false)
  const { doc } = canvas
  const canEdit = Boolean(doc) && !canvas.isReadOnly

  const stageNodes = useMemo<StageNode[]>(() => {
    const at = (column: number, y = 0) => ({ x: column * COLUMN, y })
    const trialsData = { trials, isLoading: isLoadingTrials }
    const stages: StageNode[] = [
      {
        id: "tasks",
        type: "tasks",
        ariaLabel: `Tasks, ${tasks.length}`,
        position: at(0, -INPUT_OFFSET),
        data: { ...trialsData, tasks, onOpen: onOpenTasks },
      },
      {
        id: "configs",
        type: "configs",
        ariaLabel: `Configs, ${configs.length}`,
        position: at(0, INPUT_OFFSET),
        data: { ...trialsData, configs },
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
        ariaLabel: `Verdict${failedOf(trials && verdictResults(trials))}`,
        position: at(2 + checks.length),
        data: trialsData,
      },
    ]
    return stages.map((stage) => ({
      ...stage,
      position: moved[stage.id] ?? stage.position,
    }))
  }, [
    tasks,
    configs,
    checks,
    trials,
    isLoadingTrials,
    isLoadingCounts,
    hasCounts,
    onOpenTasks,
    moved,
  ])

  const nodes = useMemo<LifecycleNode[]>(() => {
    const cards = doc ? sketchNodes(doc, selected) : []
    return [
      ...stageNodes.map((stage) => ({ ...stage, deletable: false })),
      ...cards.map((card) => ({
        ...card,
        draggable: canEdit,
        deletable: canEdit,
      })),
    ].map((node) => ({
      ...node,
      className: NODE_CLASS,
      selected: selected.has(node.id),
      // A new node object without its size is hidden and measured again, and a drag
      // that runs in between misplaces it.
      measured: measured[node.id],
    }))
  }, [stageNodes, doc, selected, canEdit, measured])

  // A controlled canvas has no selection unless its caller applies these.
  function followSelection(changes: { id: string; selected: boolean }[]) {
    if (changes.length === 0) return
    setSelected((before) => {
      const next = new Set(before)
      for (const change of changes) {
        if (change.selected) next.add(change.id)
        else next.delete(change.id)
      }
      return next
    })
  }

  // React Flow reports sizes, drags and arrow-key moves and leaves keeping them to its caller.
  function followChanges(changes: NodeChangeset<LifecycleNode>) {
    followSelection(changes.getByType("select"))
    const sized = changes
      .getByType("dimensions")
      .flatMap(({ id, dimensions }) =>
        dimensions ? [[id, dimensions] as const] : []
      )
    if (sized.length > 0) {
      setMeasured((before) => ({ ...before, ...Object.fromEntries(sized) }))
    }
    const places = changes
      .getByType("position")
      .flatMap(({ id, position, dragging }) =>
        position ? [{ id, position, dragging }] : []
      )
    const placesOf = (some: typeof places) =>
      Object.fromEntries(some.map(({ id, position }) => [id, position]))

    const cards = places.filter(({ id }) => isCardId(id))
    if (cards.length > 0) {
      canvas.change((before) => moveCards(before, placesOf(cards)))
    }
    const stages = places.filter(({ id }) => !isCardId(id))
    if (stages.length === 0) return
    setMoved((before) => ({ ...before, ...placesOf(stages) }))
    // The end of a drag and an arrow key both come with `dragging` false.
    const settled = stages.filter(({ dragging }) => !dragging)
    if (settled.length > 0) store.write({ ...moved, ...placesOf(settled) })
  }

  function putBack() {
    if (!hasMoved) return
    setMoved({})
    store.write({})
  }

  // From the nodes' places, so a line follows one that is dragged.
  const edges = useMemo<Edge[]>(() => {
    const boxes = new Map(nodes.map((node) => [node.id, boxOf(node)]))
    const boxAt = (id: string) => boxes.get(id) ?? NO_BOX
    const facing = (source: string, target: string) => {
      const [from, to] = [boxAt(source), boxAt(target)]
      const [leaves, arrives] = stepSides(to.x - from.x, to.y - from.y)
      return {
        sourceHandle: handleId("source", leaves),
        targetHandle: handleId("target", arrives),
      }
    }

    const row = ["run", ...checks.map(checkId), "verdict"]
    const step = (source: string, target: string): Edge => ({
      id: `${source} ${target}`,
      source,
      target,
      ...facing(source, target),
      markerEnd: ARROW,
    })

    const required = checks.filter((check) => check.required).map(checkId)
    const verdict = boxAt("verdict")
    const ends = [...required.map(boxAt), verdict].map(({ x }) => x)
    const stageIds = new Set(["tasks", "configs", ...row])
    // One level for every required check, so their runs to the verdict lie on one line.
    const runY =
      highestTopAcross(
        [...stageIds].map(boxAt),
        Math.min(...ends),
        Math.max(...ends)
      ) - SETTLES_CLEARANCE

    const evalOrder: Edge[] = [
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
    const links = doc
      ? sketchEdges({ ...doc, links: drawableLinks(doc, stageIds) })
      : []

    return [
      ...evalOrder.map((edge) => ({
        ...edge,
        focusable: false,
        selectable: false,
        deletable: false,
      })),
      ...links.map((edge) => ({
        ...edge,
        ...facing(edge.source, edge.target),
        deletable: canEdit,
        selected: selected.has(edge.id),
        // The inline stroke hides React Flow's own colour for a selected line.
        style: {
          ...edge.style,
          ...(selected.has(edge.id) && { stroke: "var(--color-text)" }),
        },
      })),
    ]
  }, [checks, nodes, doc, selected, canEdit])

  return (
    // Full screen is a fixed box and not the browser's own: the tasks drawer and the page's
    // dialogs are drawn outside this element, and the browser would hide them.
    <div
      className={
        isFull
          ? "fixed inset-0 z-30 flex flex-col bg-background"
          : "flex size-full flex-col"
      }
    >
      <CanvasStatus canvas={canvas} />
      <div className="min-h-0 flex-1">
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
          onEdgesChange={(changes: EdgeChangeset) =>
            followSelection(changes.getByType("select"))
          }
          nodesConnectable={canEdit}
          // A stage takes a link only near the middle of a side.
          connectionRadius={40}
          onConnect={({ source, target }) =>
            canvas.change((before) => addLink(before, source, target))
          }
          // The key is heard on the whole document, so a press in the drawer would reach here.
          deleteKeyCode={canEdit && !isTasksOpen ? DELETE_KEYS : null}
          onNodesDelete={(gone) =>
            canvas.change((before) =>
              removeCards(
                before,
                gone.map(({ id }) => id)
              )
            )
          }
          onEdgesDelete={(gone) =>
            canvas.change((before) =>
              removeLinks(
                before,
                gone.map(({ id }) => id)
              )
            )
          }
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
    </div>
  )
}

// Outside the component: React Flow listens again for each new array.
const DELETE_KEYS = ["Delete", "Backspace"]

/** Inside the canvas's box, so that full screen does not cover a failed save. */
function CanvasStatus({
  canvas: { error, unsaved, dismissUnsaved },
}: {
  canvas: ReturnType<typeof useCanvasFile>
}) {
  return (
    <div role="status" className="text-xs wrap-anywhere text-fail">
      {Boolean(error) && (
        <p className="px-3 py-1">
          Canvas file: {error instanceof Error ? error.message : String(error)}
        </p>
      )}
      {unsaved && (
        <p className="px-3 py-1">
          Changes to {unsaved.evalName} were not saved: {unsaved.message}{" "}
          <button
            type="button"
            onClick={dismissUnsaved}
            className="cursor-pointer text-accent outline-ring focus-visible:outline-2"
          >
            Dismiss
          </button>
        </p>
      )}
    </div>
  )
}

const checkId = ({ name }: { name: string }) => `check ${name}`

const failedOf = (results: CheckResults | null) =>
  results ? `, ${results.failed} failed of ${results.ran}` : ""

const NO_BOX = { x: 0, y: 0, left: 0, right: 0, top: 0 }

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
  // A node that appears later, such as a sketch card, is unmeasured for a moment and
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

/**
 * Where a node is, with `x` and `y` its middle. Its position's x is its left edge and the y
 * its middle, as `nodeOrigin` on the canvas sets.
 */
function boxOf({ position, measured }: LifecycleNode) {
  const width = measured?.width ?? STAGE_WIDTH
  const height = measured?.height ?? UNMEASURED_HEIGHT
  return {
    x: position.x + width / 2,
    y: position.y,
    left: position.x,
    right: position.x + width,
    top: position.y - height / 2,
  }
}
