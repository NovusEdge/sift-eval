import { useEffect, useRef } from "react"

/** The server refuses a longer one. */
const MOST_LABEL = 100

/** A link's label, typed where it is drawn. Enter saves; Escape or a click away does not. */
export function LabelInput({
  label,
  x,
  y,
  onSave,
  onClose,
}: {
  label: string
  /** The middle of the label, in the window. */
  x: number
  y: number
  onSave: (label: string) => void
  onClose: () => void
}) {
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    // A tick later: the wheel that asked for this still holds the focus.
    const timer = setTimeout(() => input.current?.select())
    return () => clearTimeout(timer)
  }, [])

  return (
    <input
      ref={input}
      aria-label="Link label"
      defaultValue={label}
      maxLength={MOST_LABEL}
      style={{ left: x, top: y }}
      className="fixed z-40 w-40 -translate-x-1/2 -translate-y-1/2 rounded-md border border-line bg-raised px-2 py-1 text-xs text-text outline-ring focus-visible:outline-2"
      onBlur={onClose}
      onKeyDown={(event) => {
        if (event.key === "Enter") onSave(event.currentTarget.value)
        if (event.key === "Enter" || event.key === "Escape") onClose()
      }}
    />
  )
}
