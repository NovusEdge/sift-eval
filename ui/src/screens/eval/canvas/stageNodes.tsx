import { Handle, type Node, type NodeProps, Position } from "@xyflow/react"
import { ChevronRight } from "lucide-react"

import type { TaskDefinition, TrialListItem } from "@/lib/api"

import { type ChainCheck, runCounts } from "../checkResults"
import { handleId, type Side } from "../stageSides"
import { CanvasCard } from "./CanvasCard"
import type { SketchNode } from "./sketchNodes"
import { checkLine, configsLine, tasksLine, verdictLine } from "./stageLines"

/** `trials` is null until the trials have loaded, and stays so if they fail to. */
type TrialsData = { trials: TrialListItem[] | null; isLoading: boolean }
type TasksNode = Node<
  TrialsData & { tasks: TaskDefinition[]; onOpen: () => void },
  "tasks"
>
type ConfigsNode = Node<TrialsData & { configs: string[] }, "configs">
type RunNode = Node<TrialsData, "run">
export type CheckNode = Node<
  { check: ChainCheck; isLoading: boolean; hasCounts: boolean },
  "check"
>
type VerdictNode = Node<TrialsData, "verdict">
export type StageNode =
  TasksNode | ConfigsNode | RunNode | CheckNode | VerdictNode

// React Flow builds its node renderers again whenever this object is a new one.
export const NODE_TYPES = {
  tasks: TasksStage,
  configs: ConfigsStage,
  run: RunStage,
  check: CheckStage,
  verdict: VerdictStage,
  sketch: SketchStage,
}

/** The names an input lists before it counts the rest, which keeps its height known. */
const MOST_NAMES = 4

const POSITION_OF: Record<Side, Position> = {
  top: Position.Top,
  right: Position.Right,
  bottom: Position.Bottom,
  left: Position.Left,
}
const SIDES = Object.keys(POSITION_OF) as Side[]

/**
 * A point on each side for a line to leave by and one to arrive at; the lines choose.
 * A stage's have no size, so a link can end on one but not start there.
 */
function SideHandles({
  isConnectable,
  isShown,
}: {
  isConnectable: boolean
  /** Dots that appear while the pointer is over the card. */
  isShown?: boolean
}) {
  return SIDES.flatMap((side) =>
    // The source last, so it is on top: a link drawn from a target runs backwards.
    (["target", "source"] as const).map((type) => (
      <Handle
        key={handleId(type, side)}
        id={handleId(type, side)}
        type={type}
        position={POSITION_OF[side]}
        isConnectable={isConnectable}
        className={
          isShown && isConnectable
            ? "size-2 border-0 bg-muted opacity-0 group-hover:opacity-100"
            : "size-0 min-h-0 min-w-0 border-0 bg-transparent"
        }
      />
    ))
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

/** A line of trial results as `CanvasCard` takes it. */
const resultOf = (text: string | null) => (text ? { text } : null)

function TasksStage({
  data: { tasks, trials, isLoading, onOpen },
  selected,
  isConnectable,
}: NodeProps<TasksNode>) {
  return (
    <>
      <div className="relative">
        <CanvasCard
          kind="task"
          title={`${tasks.length} ${tasks.length === 1 ? "task" : "tasks"}`}
          result={resultOf(tasksLine(tasks, trials))}
          isLoading={isLoading}
          isSelected={selected}
        >
          <Names names={tasks.map(({ name }) => name)} />
          <span className="flex items-center gap-1 text-xs text-muted">
            Prompts and tags <ChevronRight aria-hidden className="size-3" />
          </span>
        </CanvasCard>
        {/* Over the whole card, which holds text and a list and so cannot be a button. */}
        <button
          type="button"
          aria-label={`Open the ${tasks.length} tasks`}
          onClick={onOpen}
          className="absolute inset-0 cursor-pointer rounded-xl outline-ring hover:bg-text/5 focus-visible:outline-2"
        />
      </div>
      <SideHandles isConnectable={isConnectable} />
    </>
  )
}

function ConfigsStage({
  data: { configs, trials, isLoading },
  selected,
  isConnectable,
}: NodeProps<ConfigsNode>) {
  return (
    <>
      <CanvasCard
        kind="config"
        title={`${configs.length} ${configs.length === 1 ? "config" : "configs"}`}
        result={resultOf(configsLine(configs, trials))}
        isLoading={isLoading}
        isSelected={selected}
      >
        <Names names={configs} />
      </CanvasCard>
      <SideHandles isConnectable={isConnectable} />
    </>
  )
}

function RunStage({
  data: { trials, isLoading },
  selected,
  isConnectable,
}: NodeProps<RunNode>) {
  const run = trials && runCounts(trials)
  return (
    <>
      <CanvasCard
        kind="run"
        title={
          run
            ? `${run.trials} ${run.trials === 1 ? "trial" : "trials"}`
            : "Trials"
        }
        facts="Each task on each config"
        isLoading={isLoading}
        isSelected={selected}
      >
        {run && run.agentErrors + run.infraErrors > 0 && (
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
        )}
      </CanvasCard>
      <SideHandles isConnectable={isConnectable} />
    </>
  )
}

function CheckStage({
  data: { check, isLoading, hasCounts },
  selected,
  isConnectable,
}: NodeProps<CheckNode>) {
  return (
    <>
      <CanvasCard
        kind="check"
        title={check.name}
        facts={check.required ? `${check.type} · required` : check.type}
        result={checkLine(check, hasCounts)}
        isLoading={isLoading}
        isSelected={selected}
      />
      <SideHandles isConnectable={isConnectable} />
    </>
  )
}

function VerdictStage({
  data: { trials, isLoading },
  selected,
  isConnectable,
}: NodeProps<VerdictNode>) {
  return (
    <>
      <CanvasCard
        kind="verdict"
        title="verdict"
        facts="A required check that fails settles it"
        result={resultOf(verdictLine(trials))}
        isLoading={isLoading}
        isSelected={selected}
      />
      <SideHandles isConnectable={isConnectable} />
    </>
  )
}

function SketchStage({
  data: { card, isSelected },
  isConnectable,
}: NodeProps<SketchNode>) {
  const isNote = card.kind === "instruction"
  return (
    <div className="group">
      <CanvasCard
        kind={card.kind}
        title={card.title}
        text={card.text}
        badge={
          isNote
            ? undefined
            : card.kind === "branch"
              ? "Agent reshapes"
              : "Yours"
        }
        isRough={!isNote}
        isSelected={isSelected}
      />
      <SideHandles isConnectable={isConnectable} isShown />
    </div>
  )
}
