import { batchLabel, formatDay } from "./format"

/** A batch over a chart's figures: its name first where it has one, then its day. */
export function BatchCaption({
  batchId,
  name,
  startedAt,
}: {
  batchId: string
  name?: string
  startedAt: string
}) {
  if (!name) return `${formatDay(startedAt)} · ${batchLabel(batchId)}`
  return (
    <span className="flex max-w-72 items-baseline gap-1.5">
      <span title={name} className="truncate text-text">
        {name}
      </span>
      <span className="shrink-0">{formatDay(startedAt)}</span>
    </span>
  )
}
