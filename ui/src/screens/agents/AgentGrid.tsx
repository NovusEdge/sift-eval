import { AgentAvatar } from "@/components/sift/AgentAvatar"
import { ModelName, ProgramName } from "@/components/sift/ModelName"
import { Tile } from "@/components/sift/Tile"
import { TrustMark } from "@/components/sift/TrustMark"

import { type AgentRow, type OpenAgent, openLabel } from "./agentRows"
import { LastBatchFigures } from "./AgentTable"
import { CopyIdButton } from "./CopyIdButton"

export function AgentGrid({
  rows,
  onOpen,
}: {
  rows: AgentRow[]
  onOpen: OpenAgent
}) {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(20rem,1fr))] gap-4">
      {rows.map((row) => (
        <Card key={row.agent.agentId} row={row} onOpen={onOpen} />
      ))}
    </div>
  )
}

function Card({ row, onOpen }: { row: AgentRow; onOpen: OpenAgent }) {
  const { agent, gradedTrials, rateWarning, lastBatch } = row
  const meaning =
    agent.passRate === null
      ? "pass rate: no graded trials"
      : `pass rate over ${gradedTrials} graded ${gradedTrials === 1 ? "trial" : "trials"}`

  return (
    <Tile
      title={agent.program ?? "not recorded"}
      titleMark={<ProgramName program={agent.program} model={agent.model} />}
      isName
      actions={
        <span className="font-mono text-xs text-muted">{agent.version}</span>
      }
      // The cover lies over the whole card, so every other button has to be raised above it.
      className="relative outline-offset-2 outline-ring has-[[data-cover]:focus-visible]:outline-2 [&_button:not([data-cover])]:relative [&_button:not([data-cover])]:z-10"
    >
      <button
        type="button"
        data-cover
        aria-haspopup="dialog"
        aria-label={openLabel(agent)}
        onClick={(event) => onOpen(agent, event.currentTarget)}
        className="absolute inset-0 cursor-pointer rounded-xl outline-none"
      >
        {/* The cover takes the hover, and a title on the button itself would be read out as
            its description, on top of the model in the card. */}
        <span
          aria-hidden
          title={agent.model ?? undefined}
          className="absolute inset-0"
        />
      </button>
      <div className="mb-4 flex items-center gap-4 font-mono">
        <AgentAvatar agentId={agent.agentId} size={48} />
        <div className="min-w-0">
          <p>{agent.model ? <ModelName model={agent.model} /> : "?"}</p>
          <p className="text-xs text-muted">{agent.configs.join(", ")}</p>
        </div>
      </div>
      <div className="mb-1 flex h-12 items-baseline gap-2.5">
        <p className="flex items-baseline gap-2.5">
          <span className="sr-only">{meaning}: </span>
          <span className="text-[64px] leading-12 font-bold tracking-tight">
            {agent.passRate === null ? "–" : Math.round(agent.passRate * 100)}
          </span>
          {agent.passRate !== null && (
            <span className="text-2xl leading-12 font-light text-muted">%</span>
          )}
        </p>
        {rateWarning && (
          <span className="self-end">
            <TrustMark {...rateWarning} label="pass rate" />
          </span>
        )}
      </div>
      {/* The height stays without a last batch, so the lines below align across cards. */}
      <div className="mb-4 flex h-6 items-center gap-2 font-mono text-xs">
        {lastBatch && (
          <>
            <span className="text-muted">last batch</span>
            <LastBatchFigures lastBatch={lastBatch} />
          </>
        )}
      </div>
      <div className="flex items-center justify-between gap-4 font-mono text-xs text-muted">
        <span className="flex items-center gap-2">
          {agent.agentId}
          <CopyIdButton id={agent.agentId} />
        </span>
        {/* The link covers the figure, so its denominator cannot be a hover title. */}
        <span>
          {agent.trials} {agent.trials === 1 ? "trial" : "trials"}
          {gradedTrials !== agent.trials && `, ${gradedTrials} graded`}
        </span>
      </div>
    </Tile>
  )
}
