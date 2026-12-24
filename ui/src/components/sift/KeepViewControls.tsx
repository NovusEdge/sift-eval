import { Bookmark } from "lucide-react"
import { useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import type { CardView } from "@/lib/cardViews"

import { isSameView, type KeptCard, viewToKeep } from "./keptView"

/** The dialog's buttons that keep its view on the card, and take it off again. */
export function KeepViewControls({
  card,
  current,
  onReset,
}: {
  card: KeptCard
  /** The view the dialog draws now, as `viewOf` gives it. */
  current: CardView
  /** Puts the dialog back to the default. */
  onReset: () => void
}) {
  const groupRef = useRef<HTMLDivElement>(null)
  const [status, setStatus] = useState("")
  // An empty pick would read back as no pick at all.
  const canKeep =
    current.configs?.length !== 0 && !isSameView(card.shown, current)
  const hasKept = Object.values(card.stored).some(
    (value) => value !== undefined
  )

  // The pressed button goes away, and focus must not leave the dialog with it.
  function done(message: string) {
    setStatus(message)
    groupRef.current?.focus()
  }

  return (
    <div
      ref={groupRef}
      role="group"
      aria-label="Kept view"
      tabIndex={-1}
      className="flex items-center gap-2 outline-none"
    >
      {canKeep && (
        <Button
          variant="outline"
          onClick={() => {
            card.save(viewToKeep(card, current))
            done("View kept on the card")
          }}
        >
          Keep this view
        </Button>
      )}
      {hasKept && (
        <Button
          variant="outline"
          onClick={() => {
            card.save({})
            onReset()
            done("Card and chart reset to the default view")
          }}
        >
          Reset to default
        </Button>
      )}
      <span role="status" className="sr-only">
        {status}
      </span>
    </div>
  )
}

/** On a collapsed card whose view is not the default. */
export function KeptViewMark({ label }: { label: string | null }) {
  if (label === null) return null
  return (
    <span role="img" aria-label={label} title={label} className="text-muted">
      <Bookmark aria-hidden className="size-3.5" />
    </span>
  )
}
