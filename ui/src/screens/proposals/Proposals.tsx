import { fetchProposals } from "@/lib/api"
import { useLiveApi } from "@/lib/live"
import { ScreenFrame } from "@/shell/ScreenFrame"

/** Every change to a grader that an agent proposed for this eval. */
export function Proposals() {
  const { data, error } = useLiveApi(() => fetchProposals(), [], "proposals")
  return (
    <ScreenFrame
      title="Proposals"
      showFilters={false}
      error={error}
      data={data}
    />
  )
}
