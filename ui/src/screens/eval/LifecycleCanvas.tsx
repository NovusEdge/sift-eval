import {
  Background,
  type Edge,
  type EdgeChangeset,
  MarkerType,
  type Node,
  type NodeChangeset,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
} from "@xyflow/react"
import { type ComponentProps, useMemo, useRef, useState } from "react"

import { RadialMenu } from "@/components/ui/radial-menu"
import { wholeCanvasPick } from "@/composer/picks"
import type { TaskDefinition, TrialListItem } from "@/lib/api"
import { useStoredText } from "@/lib/settings"

import {
  addLink,
  isCardId,
  moveCards,
  removeCards,
  removeLinks,
  updateLink,
} from "./canvas/canvasDoc"
import type { useCanvasFile } from "./canvas/canvasFile"
import { CardDialog } from "./canvas/CardDialog"
import { CanvasTools, FIT_VIEW, type Tool } from "./canvas/CanvasTools"
import { LabelInput } from "./canvas/LabelInput"
import {
  ARROW,
  drawableLinks,
  sketchEdges,
  type SketchNode,
  sketchNodes,
} from "./canvas/sketchNodes"
import { stageInfo } from "./canvas/stageInfo"
import { type CheckNode, NODE_TYPES, type StageNode } from "./canvas/stageNodes"
import { useCanvasActions } from "./canvas/useCanvasActions"
import {
  centreOf,
  useCanvasKeys,
  useCanvasWheel,
} from "./canvas/useCanvasSurface"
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
    "Press Enter or Space to select, then Enter to open or the arrow keys to move. Delete removes a card you added.",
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

export function LifecycleCanvas(props: ComponentProps<typeof Canvas>) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  )
}

/**
 * What a trial goes through, left to right: the tasks and configs it is drawn from, the
 * agent's run, the grader's checks in run order, and the verdict. Drag a stage to move it.
 * With Select, scroll to pan; with the other tools, drag to pan and scroll to zoom. Where
 * the stages are put is kept per eval;
 * how they are connected is the eval's, and cannot be changed here. The cards and links a
 * person adds are kept in the eval's canvas file, and may end on a stage.
 */
function Canvas({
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
  const [pickedTool, setTool] = useState<Tool>("select")
  const tool = canEdit || pickedTool !== "connect" ? pickedTool : "select"
  const box = useRef<HTMLDivElement>(null)
  const { screenToFlowPosition: screenToFlow } = useReactFlow()

  /** The card or stage the dialog shows. */
  const [openId, setOpenId] = useState<string | null>(null)
  const openStage =
    openId !== null && !isCardId(openId)
      ? stageInfo(openId, { tasks, configs, checks, trials, hasCounts })
      : null
  // A card can go while its dialog is open, such as when a reload after a conflict drops it.
  const isDialogOpen =
    openStage !== null || Boolean(doc?.cards.some(({ id }) => id === openId))

  const actions = useCanvasActions({
    evalName,
    doc: doc ?? null,
    change: canvas.change,
    selected,
    select: (ids) => setSelected(new Set(ids)),
    onOpen: setOpenId,
    screenToFlow,
  })
  const { connecting, labelling } = actions
  const isConnecting = canEdit && (connecting !== null || tool === "connect")
  const wheel = useCanvasWheel({ actions, canEdit, screenToFlow })

  function pickTool(next: Tool) {
    setTool(next)
    actions.setConnecting(null)
  }

  const keys = useCanvasKeys({
    actions,
    doc: doc ?? null,
    canEdit,
    selected,
    onTool: pickTool,
    onOpen: setOpenId,
    onWheel: wheel.open,
    screenToFlow,
  })
  const labelled = doc?.links.find((link) => link.id === labelling?.id)

  const stageNodes = useMemo<StageNode[]>(() => {
    const at = (column: number, y = 0) => ({ x: column * COLUMN, y })
    const trialsData = { trials, isLoading: isLoadingTrials }
    const stages: StageNode[] = [
      {
        id: "tasks",
        type: "tasks",
        ariaLabel: `Tasks, ${tasks.length}`,
        position: at(0, -INPUT_OFFSET),
        data: { ...trialsData, tasks },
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
    moved,
  ])

  const nodes = useMemo<LifecycleNode[]>(() => {
    const cards = doc ? sketchNodes(doc, selected) : []
    return [
      ...stageNodes.map((stage) => ({ ...stage, deletable: false })),
      ...cards.map((card) => ({
        ...card,
        // A node that cannot be dragged lets a drag over it pan the canvas.
        draggable: canEdit && tool !== "move",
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
  }, [stageNodes, doc, selected, canEdit, tool, measured])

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
          // A note may still be pinned to a stage the eval no longer has.
          .filter(({ target }) => isCardId(target) || stageIds.has(target))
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
        deletable: edge.deletable ?? canEdit,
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
      <div
        ref={box}
        className="min-h-0 flex-1 outline-none"
        {...keys}
        // Before a node's own click, which would select it over the link's first end.
        onClickCapture={(event) => {
          if (!isConnecting) return
          const node = (event.target as Element).closest(".react-flow__node")
          if (!node) return
          event.stopPropagation()
          actions.connect(node.getAttribute("data-id") ?? "")
        }}
      >
        <RadialMenu {...wheel.menuProps}>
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
            // Select drags a box over empty canvas, so it pans by scrolling, which a trackpad
            // can do, or by the middle button. A pinch or Ctrl+scroll still zooms.
            panOnScroll={tool === "select"}
            selectionOnDrag={tool === "select"}
            panOnDrag={tool === "select" ? MIDDLE_BUTTON : true}
            selectionKeyCode={tool === "move" ? null : "Shift"}
            nodesDraggable={tool !== "move"}
            onNodeDoubleClick={(event, node) => {
              const onButton = (event.target as Element).closest("button")
              if (!isConnecting && !onButton) setOpenId(node.id)
            }}
            // A double-click opens; zoom has its buttons, the wheel and a pinch.
            zoomOnDoubleClick={false}
            onNodesChange={followChanges}
            onEdgesChange={(changes: EdgeChangeset) =>
              followSelection(changes.getByType("select"))
            }
            nodesConnectable={canEdit}
            onConnectEnd={wheel.onConnectEnd}
            // The label's input is placed in the window and would not follow.
            onMoveStart={() => actions.setLabelling(null)}
            // A stage takes a link only near the middle of a side.
            connectionRadius={40}
            onConnect={({ source, target }) =>
              canvas.change((before) => addLink(before, source, target))
            }
            // The key is heard on the whole document, so a press in the drawer or the dialog
            // would reach here.
            deleteKeyCode={
              canEdit && !isTasksOpen && !isDialogOpen ? DELETE_KEYS : null
            }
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
                tool={connecting ? "connect" : tool}
                onToolChange={pickTool}
                canEdit={canEdit}
                isReadOnly={canvas.isReadOnly}
                onAdd={(kind) => {
                  if (!box.current) return
                  const centre = centreOf({ currentTarget: box.current })
                  const { x, y } = screenToFlow(centre)
                  actions.add(kind, { x: x - STAGE_WIDTH / 2, y })
                }}
                onAskCanvas={
                  doc
                    ? () =>
                        actions.addPickToBar(wholeCanvasPick(doc), "canvas:*")
                    : null
                }
                hasMoved={hasMoved}
                onPutBack={putBack}
                isFull={isFull}
                onFullChange={setIsFull}
                isBusy={connecting !== null || labelling !== null}
              />
            </Panel>
            {canEdit && doc?.cards.length === 0 && !wheel.wasSeen && (
              <Panel position="bottom-center">
                <p className="text-xs text-muted">Right-click to add</p>
              </Panel>
            )}
          </ReactFlow>
        </RadialMenu>
      </div>
      {labelling && labelled && (
        <LabelInput
          key={labelling.id}
          label={labelled.label}
          x={labelling.x}
          y={labelling.y}
          onSave={(label) =>
            canvas.change((before) =>
              updateLink(before, labelling.id, { label })
            )
          }
          onClose={() => actions.setLabelling(null)}
        />
      )}
      {openId !== null && (
        <CardDialog
          key={openId}
          open={isDialogOpen}
          onOpenChange={(isOpen) => !isOpen && setOpenId(null)}
          target={isCardId(openId) ? { cardId: openId } : { stageId: openId }}
          doc={doc ?? null}
          change={canvas.change}
          stage={openStage}
          onAsk={() => {
            actions.ask(openId)
            setOpenId(null)
          }}
          onOpenTasks={() => {
            setOpenId(null)
            onOpenTasks()
          }}
          isReadOnly={canvas.isReadOnly}
          saveError={canvas.error}
        />
      )}
    </div>
  )
}

// Outside the component: React Flow listens again for each new array.
const DELETE_KEYS = ["Delete", "Backspace"]
const MIDDLE_BUTTON = [1]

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
