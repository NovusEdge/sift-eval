import { trialKey } from "@/composer/picks"
import type { AgentCall } from "@/lib/api"

/**
 * An attribute of the part of a tagged thing that an agent's frame goes round, where the
 * whole thing has no box to speak of. The frame then carries no flag.
 */
export const PRESENCE_BOX = "data-presence-box"

/** Where on a page a call is at work, as the tags `pickable` puts on the page's things. */
export type Presence = {
  /** The tag of the thing the call names, or null when it names none or more than one. */
  mark: string | null
  /** The proposal it names, whose card and page have no tag. */
  proposalId: string | null
  /** The tags of what the thing belongs to: a trial's task and config, and a check it names. */
  near: string[]
}

// The verdict colours are left out: a frame in one would read as a pass or a failure.
const AGENT_COLORS = [
  "--color-accent",
  "--color-series-cyan",
  "--color-series-pink",
  "--color-series-silver",
]

/**
 * A colour for each agent on an eval, by the order they connected in, so that two agents'
 * frames can be told apart. An agent keeps its colour while those that connected before it
 * stay. A fifth agent gets the first one's colour again.
 */
export function agentColors(
  agents: readonly { id: string; started_at: string }[]
): Map<string, string> {
  const inOrder = [...agents].sort(
    (a, b) =>
      a.started_at.localeCompare(b.started_at) || a.id.localeCompare(b.id)
  )
  return new Map(
    inOrder.map(({ id }, index) => [
      id,
      `var(${AGENT_COLORS[index % AGENT_COLORS.length]})`,
    ])
  )
}

/** `about` holds only what the call named, so any key can be missing. */
export function presenceOf({ about }: AgentCall): Presence {
  const { task, config_slug, trial_id, proposal_id, grader } = about
  const proposalId = proposal_id ?? null
  const owners = [
    task && `task:${task}`,
    config_slug && `config:${config_slug}`,
    // A call names a check by its grader.
    grader && `check:${grader}`,
  ].filter((mark) => mark !== undefined && mark !== "")
  if (task && config_slug && trial_id) {
    const mark = `trial:${trialKey({ task, config_slug, trial_id })}`
    return { mark, proposalId, near: owners }
  }
  // A list of one task's trials under one config is about both, and is neither.
  return owners.length === 1
    ? { mark: owners[0], proposalId, near: [] }
    : { mark: null, proposalId, near: owners }
}
