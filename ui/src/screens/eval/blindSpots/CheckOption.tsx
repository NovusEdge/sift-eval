import { CheckIcon } from "@/components/sift/CheckIcon"
import type { GraderDefinition } from "@/lib/api"

export type GraderCheck = GraderDefinition["checks"][number]

export function CheckOption({ check }: { check: GraderCheck }) {
  return (
    <span className="flex items-center gap-2">
      <CheckIcon type={check.type} className="text-muted" />
      <span className="min-w-0 font-mono break-all">{check.name}</span>
    </span>
  )
}
