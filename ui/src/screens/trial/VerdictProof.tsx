import type { TrialDetail } from "@/lib/api"
import { cn } from "@/lib/utils"

import { proofOfVerdict } from "./gradedVerdict"

/** The line under the verdict word that says how well founded it is. */
export function VerdictProof({
  detail,
  className,
}: {
  detail: TrialDetail
  className?: string
}) {
  const proof = proofOfVerdict(detail)
  if (!proof) return null
  return (
    <p
      title={proof.title}
      className={cn("font-mono text-xs text-muted", className)}
    >
      {proof.word} · {proof.gloss}
    </p>
  )
}
