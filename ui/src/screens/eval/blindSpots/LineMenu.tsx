import { ContextMenu } from "@base-ui/react/context-menu"
import { Menu } from "@base-ui/react/menu"
import { ChevronRight, EyeOff, ListChecks, Undo2 } from "lucide-react"
import { type ReactNode, useRef } from "react"

import {
  isOwnEvent,
  MENU_ROW,
  MenuItem,
  MenuPopup,
} from "@/components/sift/ContextMenuParts"
import { TableRow } from "@/components/ui/table"
import { cn } from "@/lib/utils"

import { CheckOption, type GraderCheck } from "./CheckOption"
import { undoLabel } from "./LineControls"

type CheckChoice = {
  /** In run order; null while they load. */
  checks: GraderCheck[] | null
  /** Why the checks could not load. */
  problem?: string | null
  disabled?: boolean
  onPick: (check: string) => void
}

/** A line's table row, with what can be done to the line on a right click or a long press. */
export function LineMenu({
  behaviour,
  name,
  isSettled,
  isByPattern,
  onIgnore,
  onUndo,
  children,
  ...choice
}: CheckChoice & {
  behaviour: string
  /** The line's name as shown, already through `printable`. */
  name: string
  isSettled: boolean
  isByPattern: boolean
  onIgnore: () => void
  onUndo: () => void
  /** The row's cells. */
  children: ReactNode
}) {
  return (
    <ContextMenu.Root>
      <ContextMenu.Trigger
        render={
          <TableRow
            data-behaviour={behaviour}
            // The symbols' grey squares would not show on the raised row.
            className={cn(
              "has-data-marked:bg-raised",
              "has-data-marked:**:data-[slot=button]:bg-surface"
            )}
          />
        }
        onContextMenu={(event) => {
          if (isOwnEvent(event)) return
          event.preventBaseUIHandler()
          // Base UI also cancels the browser's menu, from a listener on the document.
          event.stopPropagation()
        }}
        onTouchStart={(event) => {
          if (isOwnEvent(event)) return
          event.preventBaseUIHandler()
        }}
      >
        {children}
      </ContextMenu.Trigger>
      <MenuPopup aria-label={`${name} options`}>
        {isSettled ? (
          <MenuItem
            icon={Undo2}
            title={undoLabel(isByPattern)}
            disabled={choice.disabled}
            onClick={onUndo}
          >
            Undo
          </MenuItem>
        ) : (
          <>
            <MenuItem
              icon={EyeOff}
              title="Ignore: this does not matter for the eval"
              disabled={choice.disabled}
              onClick={onIgnore}
            >
              Ignore
            </MenuItem>
            <CheckedBySubmenu {...choice} />
          </>
        )}
      </MenuPopup>
    </ContextMenu.Root>
  )
}

/** Base UI marks menu filtering as a preview. */
function CheckedBySubmenu({ checks, problem, disabled, onPick }: CheckChoice) {
  const hasNoChecks = !problem && checks?.length === 0
  const searchRef = useRef<HTMLInputElement>(null)
  return (
    <Menu.FilterProvider autoHighlight>
      <ContextMenu.SubmenuRoot>
        <ContextMenu.SubmenuTrigger
          title={
            hasNoChecks
              ? "This grader has no checks"
              : "Checked by: a check in the eval already looks at this"
          }
          disabled={disabled || hasNoChecks || (!problem && !checks)}
          // Base UI leaves focus here when the pointer opened the submenu, and typing is
          // then lost instead of reaching the search field.
          onKeyDown={(event) => {
            if (event.key.length === 1 && event.key !== " ") {
              searchRef.current?.focus()
              // The parent menu's type-ahead would cancel the key, and the field would miss it.
              event.preventBaseUIHandler()
            }
          }}
          className={cn(MENU_ROW, "data-popup-open:bg-line")}
        >
          <ListChecks aria-hidden className="size-4 shrink-0 text-muted" />
          Checked by
          <ChevronRight aria-hidden className="ml-auto size-4" />
        </ContextMenu.SubmenuTrigger>
        <MenuPopup aria-label="Checked by">
          {problem ? (
            <p role="alert" className="max-w-72 px-3 py-1.5 break-words">
              {problem}
            </p>
          ) : (
            <>
              <Menu.Input
                ref={searchRef}
                aria-label="Which check looks at this?"
                placeholder="Which check looks at this?"
                className="m-1 w-64 shrink-0 rounded-sm border border-line px-2 py-1 outline-ring placeholder:text-muted focus-visible:outline-1"
              />
              <Menu.Empty>
                <p className="px-3 py-1.5 text-muted">No match</p>
              </Menu.Empty>
              <Menu.List className="max-h-72 overflow-y-auto outline-none">
                {checks?.map((check) => (
                  <MenuItem
                    key={check.name}
                    label={check.name}
                    onClick={() => onPick(check.name)}
                  >
                    <CheckOption check={check} />
                  </MenuItem>
                ))}
              </Menu.List>
            </>
          )}
        </MenuPopup>
      </ContextMenu.SubmenuRoot>
    </Menu.FilterProvider>
  )
}
