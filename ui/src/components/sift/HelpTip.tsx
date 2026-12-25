import { Popover } from "@base-ui/react/popover"
import { CircleHelp } from "lucide-react"
import type { ReactNode } from "react"

/** A question mark that opens a short explanation of the thing it sits beside. */
export function HelpTip({
  label,
  children,
}: {
  /** What is explained, for the button's name: "What the tasks strip shows". */
  label: string
  children: ReactNode
}) {
  return (
    <Popover.Root>
      <Popover.Trigger
        title={label}
        aria-label={label}
        className="inline-flex size-5 cursor-pointer items-center justify-center rounded-sm align-middle text-muted outline-ring hover:bg-raised hover:text-text focus-visible:outline-2"
      >
        <CircleHelp className="size-3.5" aria-hidden />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={8} className="z-50">
          <Popover.Popup className="flex max-w-72 flex-col gap-2 rounded-xl border border-line bg-raised px-4 py-3 font-sans text-sm font-normal text-text outline-none">
            {children}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  )
}
