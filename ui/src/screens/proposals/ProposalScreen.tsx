import { fetchProposal } from "@/lib/api"
import { useLiveApi } from "@/lib/live"
import { ScreenFrame } from "@/shell/ScreenFrame"

/** One proposal: what the agent wants to change, what it does, and the person's answer. */
export function ProposalScreen({ id }: { id: string }) {
  const { data, error } = useLiveApi(() => fetchProposal(id), [id], "proposals")
  return (
    <ScreenFrame
      title="Proposal"
      showFilters={false}
      error={error}
      data={data}
    />
  )
}
