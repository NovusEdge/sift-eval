import { Combobox as ComboboxPrimitive } from "@base-ui/react/combobox"
import { ShieldCheck } from "lucide-react"

import { SymbolButton } from "@/components/sift/SymbolButton"
import { Button } from "@/components/ui/button"
import {
  Combobox,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
  ComboboxList,
} from "@/components/ui/combobox"

import { CheckOption, type GraderCheck } from "./CheckOption"

const QUESTION = "Which check looks at this?"

/**
 * Settles by naming the check that already looks at it: a symbol on a line, or with
 * `isWorded` a button for several lines at once.
 */
export function CheckPicker({
  name,
  checks,
  problem,
  disabled = false,
  isWorded = false,
  onPick,
}: {
  /** The line's name as shown. */
  name: string
  /** In run order; null while they load. */
  checks: GraderCheck[] | null
  /** Why the checks could not load. */
  problem?: string | null
  disabled?: boolean
  isWorded?: boolean
  onPick: (check: string) => void
}) {
  const hasNoChecks = !problem && checks?.length === 0
  const label = hasNoChecks
    ? "This grader has no checks"
    : "Checked by: a check in the eval already looks at this"
  return (
    <Combobox
      items={checks ?? []}
      itemToStringLabel={(check: GraderCheck) => check.name}
      value={null}
      onValueChange={(check) => check && onPick(check.name)}
      // So that Enter after typing takes the first match; without it Enter only closes the list.
      autoHighlight
    >
      <ComboboxPrimitive.Trigger
        disabled={disabled || hasNoChecks || (!problem && !checks)}
        // Without pointer events the hover text that says why it is off cannot show.
        render={
          isWorded ? (
            <Button
              variant="outline"
              title={label}
              aria-label={`Checked by (${name})`}
              className="disabled:pointer-events-auto"
            >
              Checked by
            </Button>
          ) : (
            <SymbolButton
              label={label}
              aria-label={`${label} (${name})`}
              className="disabled:pointer-events-auto"
            >
              <ShieldCheck />
            </SymbolButton>
          )
        }
      />
      <ComboboxContent align="end" className="w-72">
        {problem ? (
          <p role="alert" className="p-3 text-sm break-words">
            {problem}
          </p>
        ) : (
          <>
            <ComboboxInput
              showTrigger={false}
              placeholder={QUESTION}
              aria-label={QUESTION}
            />
            <ComboboxEmpty>No match</ComboboxEmpty>
            <ComboboxList>
              {(check: GraderCheck) => (
                <ComboboxItem key={check.name} value={check}>
                  <CheckOption check={check} />
                </ComboboxItem>
              )}
            </ComboboxList>
          </>
        )}
      </ComboboxContent>
    </Combobox>
  )
}
