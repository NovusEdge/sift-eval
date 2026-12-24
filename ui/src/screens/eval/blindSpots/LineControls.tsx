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
  isByPattern,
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
  /** The line is settled by a pattern, which its Undo removes whole. */
  isByPattern: boolean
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
        isByPattern={isByPattern}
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

export function undoLabel(isByPattern: boolean): string {
  return isByPattern
    ? "Undo: put every line this pattern covers back in the list"
    : "Undo: put this back in the list"
}

export function UndoButton({
  name,
  isByPattern,
  ...props
}: {
  ref?: Ref<HTMLButtonElement>
  /** What is put back, as shown. */
  name: string
  isByPattern: boolean
  disabled: boolean
  onClick: () => void
}) {
  const label = undoLabel(isByPattern)
  return (
    <SymbolButton label={label} aria-label={`${label} (${name})`} {...props}>
      <Undo2 />
    </SymbolButton>
  )
}
