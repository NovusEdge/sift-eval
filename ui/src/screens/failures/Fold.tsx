import { Collapsible } from "@base-ui/react/collapsible"
import { ChevronRight } from "lucide-react"
import { type ReactNode, useState } from "react"

/** One section of the panel that opens and closes. */
export function Fold({
  title,
  summary,
  preview,
  isInitiallyOpen = false,
  children,
}: {
  title: string
  /** At the right of the header: a count, or why there is nothing to open. */
  summary: ReactNode
  /** Shown under the header while the section is closed. */
  preview?: ReactNode
  isInitiallyOpen?: boolean
  /** Null when there is nothing to open. */
  children: ReactNode
}) {
  const [isOpen, setIsOpen] = useState(isInitiallyOpen)
  return (
    <Collapsible.Root
      open={isOpen}
      onOpenChange={setIsOpen}
      disabled={children === null}
      className="border-b border-line"
    >
      <h3>
        <Collapsible.Trigger className="group flex w-full cursor-pointer items-center gap-3 rounded-sm py-4 text-left outline-ring focus-visible:outline-2 data-disabled:cursor-default data-disabled:text-muted">
          <ChevronRight
            aria-hidden
            className="size-4 shrink-0 text-muted group-data-panel-open:rotate-90"
          />
          {title}
          <span className="ml-auto min-w-0 truncate pl-6 font-mono text-muted">
            {summary}
          </span>
        </Collapsible.Trigger>
      </h3>
      {!isOpen && preview && <div className="pb-4 pl-7">{preview}</div>}
      <Collapsible.Panel className="pb-4 pl-7">{children}</Collapsible.Panel>
    </Collapsible.Root>
  )
}
