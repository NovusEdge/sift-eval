import { CopyText } from "@/components/sift/CopyText"
import { Skeleton } from "@/components/fabricui/skeleton"
import { fetchProposals } from "@/lib/api"
import { useLiveApi } from "@/lib/live"
import { evalIn, usePathname } from "@/lib/route"
import { useAgentsData } from "@/shell/connectedAgents"
import { ScreenFrame } from "@/shell/ScreenFrame"

import { connectCommands } from "./commands"
import { Notice } from "./effect/Notice"
import { ProposalBoard } from "./ProposalBoard"

/** Every change to a grader that an agent proposed for this eval. */
export function Proposals() {
  const { data, error, loading } = useLiveApi(
    () => fetchProposals(),
    [],
    "proposals"
  )
  return (
    <ScreenFrame
      title="Proposals"
      showFilters={false}
      error={error}
      data={data}
      loading={loading && <Skeleton shape="block" height={180} />}
    >
      {data && (
        <div className="flex flex-col gap-7">
          <Unreadable messages={data.unreadable} />
          {data.proposals.length === 0 ? (
            <NoProposals />
          ) : (
            <ProposalBoard entries={data.proposals} />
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
      title={`${count} ${count === 1 ? "proposal" : "proposals"} cannot be read`}
    >
      {messages.map((message) => (
        <p key={message}>{message}</p>
      ))}
    </Notice>
  )
}

function NoProposals() {
  const evalName = evalIn(usePathname())
  const { evals } = useAgentsData()
  const path =
    evals.find((entry) => entry.name === evalName)?.path ?? "/path/to/evals"
  return (
    <div className="rounded-sm border border-dashed border-line px-6 py-7 text-sm">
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
