import { CopyText } from "@/components/sift/CopyText"
import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchProposals, fetchRequests } from "@/lib/api"
import { useLiveApi } from "@/lib/live"
import { useOpenEval } from "@/shell/connectedAgents"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { connectCommands } from "./commands"
import { Notice } from "./effect/Notice"
import { ProposalBoard } from "./ProposalBoard"

async function fetchBoard() {
  const [{ proposals, unreadable }, asked] = await Promise.all([
    fetchProposals(),
    fetchRequests(),
  ])
  return {
    proposals,
    requests: asked.requests,
    unreadable: [...unreadable, ...asked.unreadable],
  }
}

/** What the person asked agents for, and every change to a grader that one proposed. */
export function Proposals() {
  const { data, error, loading, refetch } = useLiveApi(
    fetchBoard,
    [],
    "proposals"
  )
  const { entry, agents, areAgentsKnown } = useOpenEval()
  // A request's column follows whether its agent is still connected.
  const board = areAgentsKnown ? data : null
  return (
    <ScreenFrame
      title="Threads"
      showFilters={false}
      error={error}
      data={board}
      loading={
        (loading || !areAgentsKnown) && <Skeleton shape="block" height={180} />
      }
    >
      {board && (
        <div className="flex flex-col gap-7">
          <Unreadable messages={board.unreadable} />
          {board.proposals.length === 0 && board.requests.length === 0 ? (
            <NoProposals path={entry?.path ?? "/path/to/evals"} />
          ) : (
            <ProposalBoard
              entries={board.proposals}
              requests={board.requests}
              agents={agents}
              onChanged={() => refetch()}
            />
          )}
        </div>
      )}
    </ScreenFrame>
  )
}

function Unreadable({ messages }: { messages: string[] }) {
  if (messages.length === 0) return null
  const count = messages.length
  return (
    <Notice
      tone="error"
      title={`${count} ${count === 1 ? "file" : "files"} cannot be read`}
    >
      {messages.map((message) => (
        <p key={message}>{message}</p>
      ))}
    </Notice>
  )
}

function NoProposals({ path }: { path: string }) {
  return (
    <div className="rounded-xl border border-dashed border-line px-6 py-7 text-sm">
      <p className="font-medium">No proposals yet</p>
      <p className="mt-1 max-w-2xl text-muted">
        An agent with sift's tools can propose a change to a grader. You accept
        it here, or send it back. To connect one, run:
      </p>
      <div className="mt-3 flex max-w-2xl flex-col gap-2">
        {connectCommands(path).map((command) => (
          <CopyText key={command} text={command} />
        ))}
      </div>
    </div>
  )
}
