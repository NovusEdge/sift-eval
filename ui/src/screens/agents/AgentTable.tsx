import { ChangeArrow } from "@/components/sift/ChangeArrow"
import { LinkRow } from "@/components/sift/LinkRow"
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
import { Link } from "@/lib/route"

import type { AgentRow, LastBatch } from "./agentRows"
import { CopyIdButton } from "./CopyIdButton"

const HEAD = "h-10 text-xs font-normal text-muted"

export function AgentTable({ rows }: { rows: AgentRow[] }) {
  return (
    <div className="rounded-sm border border-line bg-surface">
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
            <Row key={row.agent.agentId} row={row} />
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function Row({ row }: { row: AgentRow }) {
  const { agent, gradedTrials, rateWarning, lastBatch } = row
  const program = agent.program ?? "not recorded"
  const configs = agent.configs.join(", ")
  const destination = { to: "/", filters: { agent: agent.agentId } }
  const name = [
    agent.program ?? "agent not recorded",
    agent.version,
    configs,
    agent.agentId,
  ]
    .filter(Boolean)
    .join(" ")

  return (
    <LinkRow {...destination} className="h-18">
      <TableCell>
        <Link
          {...destination}
          aria-label={`${name}: open in Overview`}
          className="rounded-sm outline-ring focus-visible:outline-2 focus-visible:outline-offset-4"
        >
          {program} <span className="text-xs text-muted">{agent.version}</span>
        </Link>
      </TableCell>
      <TableCell>{agent.model ?? "–"}</TableCell>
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
    </LinkRow>
  )
}

function LastBatchFigures({ lastBatch }: { lastBatch: LastBatch }) {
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
