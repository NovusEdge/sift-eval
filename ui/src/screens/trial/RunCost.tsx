import type { RunRecord } from "@/lib/api"
import { formatCost } from "@/lib/data/cost"

/** The cost and who worked it out, over the token counts. */
export function RunCost({ usage }: { usage: RunRecord["usage"] }) {
  const cost = usage?.cost_usd ?? null
  const counts = [
    [usage?.input_tokens, "in"],
    [usage?.output_tokens, "out"],
    [usage?.cache_read_tokens, "cached"],
  ] as const
  const hasCounts = counts.some(([count]) => count !== undefined)
  return (
    <>
      {cost === null ? (
        <>
          <span aria-hidden>?</span>
          <span className="sr-only">not recorded</span>
        </>
      ) : (
        <>
          {formatCost(cost)}
          <span className="whitespace-nowrap text-muted">
            {" · "}
            {usage?.cost_from === "prices"
              ? "from config prices"
              : "from agent"}
          </span>
        </>
      )}
      {hasCounts && (
        <span className="block text-xs text-muted">
          {counts.map(([count, name], index) => (
            <span key={name}>
              <span className="whitespace-nowrap">
                {count === undefined ? "?" : compact(count)} {name}
                {index < counts.length - 1 && " ·"}
              </span>{" "}
            </span>
          ))}
        </span>
      )}
    </>
  )
}

const compact = (count: number) =>
  count.toLocaleString("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  })
