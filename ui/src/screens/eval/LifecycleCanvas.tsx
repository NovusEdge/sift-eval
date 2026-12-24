import {
  Background,
  ControlButton,
  Controls,
  type Edge,
  Handle,
  MarkerType,
  type Node,
  type NodeChangeset,
  type NodeProps,
  Position,
  ReactFlow,
} from "@xyflow/react"
import {
  Bot,
  ChevronRight,
  Gavel,
  ListTodo,
  SlidersHorizontal,
  Undo2,
} from "lucide-react"
import { type ReactNode, useMemo, useState } from "react"

import { Skeleton } from "@/components/fabricui/skeleton"
import { withoutGrade } from "@/components/sift/format"
import type { TaskDefinition, TrialListItem } from "@/lib/api"

import { CheckCard, Results } from "./CheckCard"
import {
  type ChainCheck,
  type CheckResults,
  runCounts,
  verdictResults,
} from "./checkResults"
import { movedStagesStore } from "./movedStages"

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
type LifecycleNode = TasksNode | ConfigsNode | RunNode | CheckNode | VerdictNode

// React Flow builds its node renderers again whenever this object is a new one.
const NODE_TYPES = {
  tasks: TasksStage,
  configs: ConfigsStage,
  run: RunStage,
  check: CheckStage,
  verdict: VerdictStage,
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
// Up from a required check, over the checks after it and down into the verdict.
const SETTLES = {
  type: "smoothstep",
  pathOptions: { offset: 36, borderRadius: 4 },
  labelStyle: { fill: "var(--color-fail)", fontSize: 12 },
  labelBgPadding: [8, 4] as [number, number],
  style: { stroke: "var(--color-fail)", strokeDasharray: "4 4" },
  markerEnd: { type: MarkerType.ArrowClosed, color: "var(--color-fail)" },
}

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
  onOpenTasks: () => void
}) {
  const store = movedStagesStore(evalName)
  const [moved, setMoved] = useState(store.read)
  const [measured, setMeasured] = useState<Record<string, Node["measured"]>>({})
  const hasMoved = Object.keys(moved).length > 0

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
    return stages.map((stage) => ({
      ...stage,
      position: moved[stage.id] ?? stage.position,
      // A new node object without its size is hidden and measured again, and a drag
      // that runs in between misplaces it.
      measured: measured[stage.id],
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

  const edges = useMemo<Edge[]>(() => {
    const row = ["run", ...checks.map(checkId), "verdict"]
    const step = (source: string, target: string): Edge => ({
      id: `${source} ${target}`,
      source,
      sourceHandle: "out",
      target,
      targetHandle: "in",
      markerEnd: ARROW,
    })
    return [
      step("tasks", "run"),
      step("configs", "run"),
      ...row.slice(1).map((target, index) => step(row[index], target)),
      ...checks
        .filter(({ required }) => required)
        .map((check, index, required): Edge => ({
          id: `${checkId(check)} settles`,
          source: checkId(check),
          sourceHandle: "settles",
          target: "verdict",
          targetHandle: "settled",
          ...SETTLES,
          // The lines share their run to the verdict, so one of them says it for all.
          label:
            index === required.length - 1
              ? "a fail settles the verdict"
              : undefined,
        })),
    ]
  }, [checks])

  return (
    <ReactFlow
      aria-label="What a trial goes through, from the tasks to the verdict"
      className="dark"
      nodes={nodes}
      edges={edges}
      nodeTypes={NODE_TYPES}
      // A node's y is its middle, so stages of different heights share a centre line.
      nodeOrigin={[0, 0.5]}
      fitView
      // Below 0.7 the counts are too small to read, so a narrow window shows the
      // middle of the row and the rest is a drag away.
      fitViewOptions={{ padding: "4%", minZoom: 0.7, maxZoom: 1 }}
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
    >
      <Background gap={24} />
      <Controls showInteractive={false}>
        {/* Always there: unmounting it on click would drop keyboard focus. */}
        <ControlButton
          onClick={putBack}
          aria-disabled={!hasMoved}
          title="Put the stages back"
          aria-label="Put the stages back"
          // React Flow styles `:disabled` only, and by fill, which leaves this icon's lines.
          className="aria-disabled:pointer-events-none aria-disabled:[&_svg]:opacity-40"
        >
          <Undo2 />
        </ControlButton>
      </Controls>
    </ReactFlow>
  )
}

const checkId = ({ name }: { name: string }) => `check ${name}`

const positionsOf = (stages: LifecycleNode[]) =>
  Object.fromEntries(stages.map(({ id, position }) => [id, position]))

const failedOf = (results: CheckResults | null) =>
  results ? `, ${results.failed} failed of ${results.ran}` : ""

const HANDLE = "size-0 min-h-0 min-w-0 border-0 bg-transparent"

function In() {
  return (
    <Handle
      id="in"
      type="target"
      position={Position.Left}
      isConnectable={false}
      className={HANDLE}
    />
  )
}

function Out() {
  return (
    <Handle
      id="out"
      type="source"
      position={Position.Right}
      isConnectable={false}
      className={HANDLE}
    />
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
      className="relative flex flex-col gap-4 rounded-sm border border-line bg-surface p-4 text-sm"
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
          className="absolute inset-0 cursor-pointer rounded-sm outline-ring hover:bg-text/5 focus-visible:outline-2"
        />
      </Stage>
      <Out />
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
      <Out />
    </>
  )
}

const FIGURE = "text-[64px] leading-14 font-bold tracking-tighter"

function RunStage({ data: { trials, isLoading } }: NodeProps<RunNode>) {
  const run = trials && runCounts(trials)
  return (
    <>
      <In />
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
          isLoading && <Skeleton shape="block" height={56} />
        )}
      </Stage>
      <Out />
    </>
  )
}

function CheckStage({ data }: NodeProps<CheckNode>) {
  return (
    <>
      <In />
      <div
        style={{ width: STAGE_WIDTH, minHeight: CHECK_HEIGHT }}
        className="flex flex-col *:flex-1"
      >
        <CheckCard {...data} />
      </div>
      <Out />
      {data.check.required && (
        <Handle
          id="settles"
          type="source"
          position={Position.Top}
          isConnectable={false}
          className={HANDLE}
        />
      )}
    </>
  )
}

function VerdictStage({ data: { trials, isLoading } }: NodeProps<VerdictNode>) {
  const verdicts = trials && verdictResults(trials)
  return (
    <>
      <In />
      <Handle
        id="settled"
        type="target"
        position={Position.Top}
        isConnectable={false}
        className={HANDLE}
      />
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
          isLoading && <Skeleton shape="block" height={118} />
        )}
      </Stage>
    </>
  )
}
