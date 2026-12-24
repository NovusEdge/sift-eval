import { Button } from "@/components/ui/button"

import type { GraderCheck } from "./CheckOption"
import { CheckPicker } from "./CheckPicker"
import type { DecisionChoice } from "./useDecisionActions"

/** What can be done to the ticked lines at once. */
export function SelectionBar({
  count,
  countText,
  checks,
  problem,
  disabled,
  onSettle,
  onClear,
}: {
  count: number
  /** How many are ticked, and how many of those the page does not show. */
  countText: string
  checks: GraderCheck[] | null
  problem: string | null
  disabled: boolean
  onSettle: (choice: DecisionChoice) => void
  onClear: () => void
}) {
  return (
    <div className="flex min-h-14 flex-wrap items-center gap-3 rounded-sm bg-raised px-4 py-2">
      <span className="mr-1 font-medium">{countText}</span>
      <Button
        variant="outline"
        title="Ignore: these do not matter for the eval"
        disabled={disabled}
        onClick={() => onSettle({ ignored: true })}
      >
        Ignore
      </Button>
      <CheckPicker
        isWorded
        name={`${count} ticked`}
        checks={checks}
        problem={problem}
        disabled={disabled}
        onPick={(check) => onSettle({ check })}
      />
      <Button variant="ghost" onClick={onClear}>
        Clear
      </Button>
      <span className="ml-auto text-muted">
        Saved as {count === 1 ? "1 decision" : `${count} separate decisions`}.
        New files are not covered.
      </span>
    </div>
  )
}
