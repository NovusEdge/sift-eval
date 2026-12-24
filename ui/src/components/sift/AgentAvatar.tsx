import { avatarCells } from "./avatarCells"

/** Cells of margin around the creature, in a view of nine cells a side. */
const MARGIN = 1

/**
 * A small creature drawn from an agent's id, so the same agent looks the same on every
 * screen. One colour for all of them: the series colours already mean a config.
 */
export function AgentAvatar({
  agentId,
  cell = 3,
}: {
  agentId: string
  /** A cell's side in pixels. Whole, or the cells come out uneven. */
  cell?: number
}) {
  const cells = avatarCells(agentId)
  const side = cells.length + 2 * MARGIN
  return (
    <svg
      aria-hidden
      viewBox={`${-MARGIN} ${-MARGIN} ${side} ${side}`}
      width={side * cell}
      height={side * cell}
      shapeRendering="crispEdges"
      className="shrink-0 rounded-sm bg-raised text-accent"
    >
      {cells.flatMap((row, y) =>
        row.map(
          (isFilled, x) =>
            isFilled && (
              <rect
                key={`${x} ${y}`}
                x={x}
                y={y}
                width={1}
                height={1}
                fill="currentColor"
              />
            )
        )
      )}
    </svg>
  )
}
