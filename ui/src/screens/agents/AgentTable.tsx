import { AgentAvatar } from "@/components/sift/AgentAvatar"
import { ChangeArrow } from "@/components/sift/ChangeArrow"
import { LinkRow } from "@/components/sift/LinkRow"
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
import { Link } from "@/lib/route"

import { type AgentRow, type LastBatch, overviewLink } from "./agentRows"
import { CopyIdButton } from "./CopyIdButton"

const HEAD = "h-10 text-xs font-normal text-muted"

export function AgentTable({ rows }: { rows: AgentRow[] }) {
  return (
    <Table className="font-mono [&_td:first-child]:pl-6 [&_td:last-child]:pr-6 [&_th:first-child]:pl-6 [&_th:last-child]:pr-6">
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead className={HEAD}>agent</TableHead>
          <TableHead className={HEAD}>model</TableHead>
          <TableHead className={HEAD}>config</TableHead>
          <TableHead data-block="agents.id" className={HEAD}>
            id
          </TableHead>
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
  )
}

function Row({ row }: { row: AgentRow }) {
  const { agent, gradedTrials, rateWarning, lastBatch } = row
  const configs = agent.configs.join(", ")
  const { destination, label } = overviewLink(agent)

  return (
    <LinkRow {...destination} className="h-18">
      <TableCell>
        <span className="flex items-center gap-3">
          <span data-block="agents.avatar" className="contents">
            <AgentAvatar agentId={agent.agentId} size={32} />
          </span>
          <Link
            {...destination}
            aria-label={label}
            className="rounded-sm outline-ring focus-visible:outline-2 focus-visible:outline-offset-4"
          >
            <ProgramName program={agent.program} model={agent.model} />{" "}
            <span className="text-xs text-muted">{agent.version}</span>
          </Link>
        </span>
      </TableCell>
      <TableCell>
        {agent.model ? <ModelName model={agent.model} /> : "–"}
      </TableCell>
      <TableCell>{configs}</TableCell>
      <TableCell data-block="agents.id">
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
