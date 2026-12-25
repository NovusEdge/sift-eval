import { AgentAvatar } from "@/components/sift/AgentAvatar"
import { ChangeArrow } from "@/components/sift/ChangeArrow"
import { isRowClick } from "@/components/sift/LinkRow"
import { ModelName, ProgramName } from "@/components/sift/ModelName"
import { PassRate } from "@/components/sift/PassRate"
import { TrustMark } from "@/components/sift/TrustMark"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"

import {
  type AgentRow,
  type LastBatch,
  type OpenAgent,
  openLabel,
} from "./agentRows"
import { CopyIdButton } from "./CopyIdButton"

const HEAD = "h-10 text-xs font-normal text-muted"

export function AgentTable({
  rows,
  onOpen,
}: {
  rows: AgentRow[]
  onOpen: OpenAgent
}) {
  return (
    <Table className="font-mono [&_td:first-child]:pl-6 [&_td:last-child]:pr-6 [&_th:first-child]:pl-6 [&_th:last-child]:pr-6">
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead className={HEAD}>agent</TableHead>
          <TableHead className={HEAD}>model</TableHead>
          <TableHead className={HEAD}>config</TableHead>
          <TableHead className={HEAD}>id</TableHead>
          <TableHead className={HEAD}>pass rate</TableHead>
          <TableHead
            className={HEAD}
            title="The agent's latest graded batch against its previous graded one"
          >
            last batch
          </TableHead>
          <TableHead className={`${HEAD} text-right`}>trials</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <Row key={row.agent.agentId} row={row} onOpen={onOpen} />
        ))}
      </TableBody>
    </Table>
  )
}

function Row({ row, onOpen }: { row: AgentRow; onOpen: OpenAgent }) {
  const { agent, gradedTrials, rateWarning, lastBatch } = row
  const configs = agent.configs.join(", ")

  return (
    // A click anywhere in the row opens it; the keyboard has the button in its first cell.
    <TableRow
      onClick={(event) => {
        if (isRowClick(event)) onOpen(agent, event.currentTarget)
      }}
      className="h-18 cursor-pointer"
    >
      <TableCell>
        <span className="flex items-center gap-3">
          <AgentAvatar agentId={agent.agentId} size={32} />
          <button
            type="button"
            aria-haspopup="dialog"
            aria-label={openLabel(agent)}
            onClick={(event) =>
              onOpen(agent, event.currentTarget.closest("tr")!)
            }
            className="cursor-pointer rounded-sm text-left outline-ring focus-visible:outline-2 focus-visible:outline-offset-4"
          >
            <ProgramName program={agent.program} model={agent.model} />{" "}
            <span className="text-xs text-muted">{agent.version}</span>
          </button>
        </span>
      </TableCell>
      <TableCell>
        {agent.model ? <ModelName model={agent.model} /> : "?"}
      </TableCell>
      <TableCell>{configs}</TableCell>
      <TableCell>
        <span className="flex items-center gap-4 text-xs text-muted">
          {agent.agentId}
          <CopyIdButton id={agent.agentId} />
        </span>
      </TableCell>
      <TableCell>
        <span className="flex items-center gap-1">
          <PassRate rate={agent.passRate} gradedTrials={gradedTrials} />
          {rateWarning && <TrustMark {...rateWarning} label="pass rate" />}
        </span>
      </TableCell>
      <TableCell>
        {lastBatch && <LastBatchFigures lastBatch={lastBatch} />}
      </TableCell>
      <TableCell className="text-right">{agent.trials}</TableCell>
    </TableRow>
  )
}

export function LastBatchFigures({ lastBatch }: { lastBatch: LastBatch }) {
  const { rate, gradedTrials, rateWarning } = lastBatch
  const { previousRate, changeWarning } = lastBatch
  return (
    <span className="flex items-center gap-1">
      <PassRate rate={rate} gradedTrials={gradedTrials} />
      {rateWarning && <TrustMark {...rateWarning} label="last batch" />}
      <span className="ml-1 flex items-center gap-1">
        <ChangeArrow rate={rate} previousRate={previousRate} />
        {changeWarning && <TrustMark {...changeWarning} label="change" />}
      </span>
    </span>
  )
}
