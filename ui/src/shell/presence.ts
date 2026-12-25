import { trialKey } from "@/composer/picks"
import type { AgentCall } from "@/lib/api"

/**
 * An attribute of the part of a tagged thing that an agent's frame goes round, where the
 * whole thing has no box to speak of. The frame then carries no face.
 */
export const PRESENCE_BOX = "data-presence-box"

/** Where on a page a call is at work, as the tags `pickable` puts on the page's things. */
export type Presence = {
  /** The tag of the thing the call names, or null when it names none or more than one. */
  mark: string | null
  /** The proposal it names, whose card and page have no tag. */
  proposalId: string | null
  /** The tags of what the thing belongs to: a trial's task and config. */
  near: string[]
}

/** `about` holds only what the call named, so any key can be missing. */
export function presenceOf({ about }: AgentCall): Presence {
  const { task, config_slug, trial_id, proposal_id } = about
  const proposalId = proposal_id ?? null
  const owners = [
    task && `task:${task}`,
    config_slug && `config:${config_slug}`,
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
