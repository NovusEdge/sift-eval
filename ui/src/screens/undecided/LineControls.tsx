import { EyeOff, Undo2 } from "lucide-react"
import { type Ref, useEffect, useRef } from "react"

import { SymbolButton } from "@/components/sift/SymbolButton"

import type { GraderCheck } from "./CheckOption"
import { CheckPicker } from "./CheckPicker"
import type { FocusRequest } from "./focusRequest"

/** The symbols at the end of a line: Ignore and Checked by, or Undo once it is settled. */
export function LineControls({
  name,
  isSettled,
  checks,
  problem,
  disabled,
  focusRequest,
  onIgnore,
  onPick,
  onUndo,
}: {
  /** The line's name as shown, already through `printable`. */
  name: string
  isSettled: boolean
  checks: GraderCheck[] | null
  problem: string | null
  disabled: boolean
  /** Each new object moves the focus to this line's first symbol. */
  focusRequest: FocusRequest | null
  onIgnore: () => void
  onPick: (check: string) => void
  onUndo: () => void
}) {
  const first = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (focusRequest?.isWanted()) first.current?.focus()
  }, [focusRequest])

  if (isSettled) {
    return (
      <UndoButton
        ref={first}
        name={name}
        disabled={disabled}
        onClick={onUndo}
      />
    )
  }
  const ignoreLabel = "Ignore: this does not matter for the eval"
  return (
    <>
      <SymbolButton
        ref={first}
        label={ignoreLabel}
        aria-label={`${ignoreLabel} (${name})`}
        disabled={disabled}
        onClick={onIgnore}
      >
        <EyeOff />
      </SymbolButton>
      <CheckPicker
        name={name}
        checks={checks}
        problem={problem}
        disabled={disabled}
        onPick={onPick}
      />
    </>
  )
}

export function UndoButton({
  name,
  ...props
}: {
  ref?: Ref<HTMLButtonElement>
  /** What is put back, as shown. */
  name: string
  disabled: boolean
  onClick: () => void
}) {
  const label = "Undo: put this back in the list"
  return (
    <SymbolButton label={label} aria-label={`${label} (${name})`} {...props}>
      <Undo2 />
    </SymbolButton>
  )
}
