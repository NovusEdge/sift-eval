import { DitherAvatar } from "@/components/dither-kit"

/** Drawn from an agent's id, so an agent always looks the same. */
export function AgentAvatar({
  agentId,
  size,
}: {
  agentId: string
  /** The drawing's side in pixels. It has 32 pixels a side, so 32 and 48 keep them even. */
  size: number
}) {
  return (
    // The kit labels the drawing with its seed, and an id read out before each agent is noise.
    <span aria-hidden className="shrink-0 rounded-sm bg-raised p-1">
      <DitherAvatar name={agentId} size={size} />
    </span>
  )
}
