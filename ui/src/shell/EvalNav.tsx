import { Collapsible } from "@base-ui/react/collapsible"
import { Popover } from "@base-ui/react/popover"
import {
  FileDiff,
  ListChecks,
  type LucideIcon,
  ScanEye,
  Workflow,
} from "lucide-react"
import { type FocusEvent, useContext, useRef, useState } from "react"

import { Link, useRoute } from "@/lib/route"
import { cn } from "@/lib/utils"
import { UndecidedContext } from "@/screens/eval/blindSpots/useUndecidedReport"

import { type EvalLeaf, evalLeafOf } from "./evalLeaves"
import { FadingText } from "./FadingText"
import { QUIET_ROW, ROW } from "./sidebarRow"

type Leaf = {
  path: EvalLeaf
  label: string
  icon: LucideIcon
  /** What waits for the person there, and the words for it. */
  count: number
  countWords: string
}

/** Eval in the sidebar, with its screens: a tree when open, a flyout from the rail. */
export function EvalNav({
  waiting,
  isCollapsed,
  className,
}: {
  /** Proposals that wait for the person. */
  waiting: number
  isCollapsed: boolean
  className: string
}) {
  const { screen } = useRoute()
  const openLeaf = evalLeafOf(screen)
  const toDecide = useContext(UndecidedContext)?.toDecide ?? 0
  const leaves: Leaf[] = [
    {
      path: "/eval",
      label: "Checks & tasks",
      icon: ListChecks,
      count: 0,
      countWords: "",
    },
    {
      path: "/eval/blind-spots",
      label: "Blind spots",
      // Not an eye struck through: on the Blind spots screen that one ignores a line.
      icon: ScanEye,
      count: toDecide,
      countWords: "to decide",
    },
    {
      path: "/eval/proposals",
      label: "Proposals",
      icon: FileDiff,
      count: waiting,
      countWords: waiting === 1 ? "waits" : "wait",
    },
  ]

  if (isCollapsed) {
    return (
      <RailEval
        leaves={leaves}
        openLeaf={openLeaf}
        waiting={waiting}
        className={className}
      />
    )
  }
  return (
    <div>
      <Link
        to="/eval"
        title="Eval"
        className={cn(ROW, openLeaf ? "text-text" : QUIET_ROW, className)}
      >
        <Workflow
          aria-hidden
          className={cn("size-5 shrink-0", openLeaf && "text-accent")}
        />
        <FadingText isHidden={false}>Eval</FadingText>
        {!openLeaf && (
          <Count
            value={waiting}
            words={waiting === 1 ? "proposal waits" : "proposals wait"}
          />
        )}
      </Link>
      <Collapsible.Root open={openLeaf !== null}>
        <Collapsible.Panel className="h-(--collapsible-panel-height) overflow-hidden transition-[height] duration-200 data-ending-style:h-0 data-starting-style:h-0 motion-reduce:transition-none">
          <ul className="mt-0.5 mb-1 ml-5 flex flex-col gap-0.5 border-l border-line pl-3">
            {leaves.map((leaf) => (
              <li key={leaf.path}>
                <LeafLink leaf={leaf} isCurrent={leaf.path === openLeaf} />
              </li>
            ))}
          </ul>
        </Collapsible.Panel>
      </Collapsible.Root>
    </div>
  )
}

function RailEval({
  leaves,
  openLeaf,
  waiting,
  className,
}: {
  leaves: Leaf[]
  openLeaf: EvalLeaf | null
  waiting: number
  className: string
}) {
  const [isOpen, setOpen] = useState(false)
  // Escape hands the focus back to the link, which must not open the flyout again.
  const isDismissed = useRef(false)

  function openOnKeyboardFocus({ currentTarget }: FocusEvent<HTMLElement>) {
    const wasDismissed = isDismissed.current
    isDismissed.current = false
    if (!wasDismissed && currentTarget.matches(":focus-visible")) setOpen(true)
  }

  return (
    <Popover.Root
      open={isOpen}
      onOpenChange={(open, { reason }) => {
        isDismissed.current = reason === "escape-key"
        setOpen(open)
      }}
    >
      <Popover.Trigger
        openOnHover
        delay={100}
        closeDelay={100}
        nativeButton={false}
        render={<Link to="/eval" />}
        // Base UI would call it a button, and it goes to a screen.
        role="link"
        aria-current={openLeaf ? "page" : undefined}
        onFocus={openOnKeyboardFocus}
        onBlur={() => {
          isDismissed.current = false
        }}
        className={cn(
          ROW,
          openLeaf ? "bg-raised font-medium text-text" : QUIET_ROW,
          className
        )}
      >
        <span className="relative flex shrink-0">
          <Workflow
            aria-hidden
            className={cn("size-5", openLeaf && "text-accent")}
          />
          {waiting > 0 && (
            <span
              aria-hidden
              className="absolute -top-0.5 -right-0.5 size-1.5 rounded-full bg-undecided"
            />
          )}
        </span>
        <FadingText isHidden>Eval</FadingText>
        {waiting > 0 && (
          <span className="sr-only">
            {waiting} {waiting === 1 ? "proposal waits" : "proposals wait"}
          </span>
        )}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner
          side="right"
          align="start"
          sideOffset={12}
          className="z-50"
        >
          <Popover.Popup
            initialFocus={false}
            className="flex w-48 flex-col rounded-xl border border-line bg-raised p-1.5 text-sm text-text outline-none"
          >
            <Popover.Title className="px-2.5 py-1.5 text-xs text-muted">
              Eval
            </Popover.Title>
            {leaves.map((leaf) => (
              <LeafLink
                key={leaf.path}
                leaf={leaf}
                isCurrent={leaf.path === openLeaf}
                isInFlyout
                onFollow={(row) => {
                  // The focus goes back to the icon, as after Escape.
                  isDismissed.current = row.contains(document.activeElement)
                  setOpen(false)
                }}
              />
            ))}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  )
}

function LeafLink({
  leaf: { path, label, icon: Icon, count, countWords },
  isCurrent,
  isInFlyout = false,
  onFollow,
}: {
  leaf: Leaf
  isCurrent: boolean
  isInFlyout?: boolean
  onFollow?: (row: HTMLElement) => void
}) {
  // The flyout is on the raised colour itself.
  const fill = isInFlyout ? "bg-surface" : "bg-raised"
  const quiet = isInFlyout ? "hover:bg-surface" : QUIET_ROW
  return (
    <Link
      to={path}
      onClick={(event) => onFollow?.(event.currentTarget)}
      aria-current={isCurrent ? "page" : undefined}
      className={cn(
        "flex h-8 items-center gap-2 rounded-md px-2.5 text-sm whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
        isCurrent ? cn(fill, "font-medium text-text") : quiet
      )}
    >
      <Icon aria-hidden className="size-4 shrink-0" />
      {label}
      <Count value={count} words={countWords} />
    </Link>
  )
}

/** Amber at the end of a row, and nothing at zero or while it is not known. */
function Count({ value, words }: { value: number; words: string }) {
  if (value <= 0) return null
  return (
    <span className="ml-auto pl-2 font-mono text-xs font-normal text-undecided">
      {value}
      <span className="sr-only"> {words}</span>
    </span>
  )
}
