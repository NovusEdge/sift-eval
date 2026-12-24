import { EyeOff, Undo2 } from "lucide-react"
import { type Ref, useEffect, useRef } from "react"

import { SymbolButton } from "@/components/sift/SymbolButton"

import type { GraderCheck } from "./CheckOption"
import { CheckPicker } from "./CheckPicker"

/** The symbols at the end of a line: Ignore and Checked by, or Undo once it is settled. */
export function LineControls({
  isSettled,
  checks,
  problem,
  disabled,
  focusRequest,
  onIgnore,
  onPick,
  onUndo,
}: {
  isSettled: boolean
  checks: GraderCheck[] | null
  problem: string | null
  disabled: boolean
  /** Each new object moves the focus to this line's first symbol. */
  focusRequest: object | null
  onIgnore: () => void
  onPick: (check: string) => void
  onUndo: () => void
}) {
  const first = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (focusRequest) first.current?.focus()
  }, [focusRequest])

  if (isSettled) {
    return <UndoButton ref={first} disabled={disabled} onClick={onUndo} />
  }
  return (
    <>
      <SymbolButton
        ref={first}
        label="Ignore: this does not matter for the eval"
        disabled={disabled}
        onClick={onIgnore}
      >
        <EyeOff />
      </SymbolButton>
      <CheckPicker
        checks={checks}
        problem={problem}
        disabled={disabled}
        onPick={onPick}
      />
    </>
  )
}

export function UndoButton(props: {
  ref?: Ref<HTMLButtonElement>
  disabled: boolean
  onClick: () => void
}) {
  return (
    <SymbolButton label="Undo: put this back in the list" {...props}>
      <Undo2 />
    </SymbolButton>
  )
}
