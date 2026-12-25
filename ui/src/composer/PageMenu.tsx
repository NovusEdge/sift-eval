import { Menu } from "@base-ui/react/menu"
import { ExternalLink, Link2, MessageSquare, X } from "lucide-react"
import { type RefObject, useEffect, useState } from "react"

import {
  MENU_ROW,
  MenuItem,
  MenuPopup,
  MenuSeparator,
} from "@/components/sift/ContextMenuParts"

import { type Target, thingAt } from "./pickable"
import { PickOutline } from "./PickMarks"

type Opened = {
  target: Target
  /** Where a click on the thing would lead. The browser's own menu would have offered it. */
  href: string | null
  x: number
  y: number
}

/**
 * The right click on a thing of the page that can be picked: it puts the thing in the bar.
 * Anything else keeps the browser's menu, and so does a click on selected text, to copy it.
 */
export function PageMenu({
  askLabel,
  isPicked,
  onToggle,
  bar,
}: {
  /** What putting a thing in the bar is for. */
  askLabel: string
  isPicked: (target: Target) => boolean
  onToggle: (target: Target) => void
  /** Takes the focus once a thing is in it. */
  bar: RefObject<HTMLTextAreaElement | null>
}) {
  const [opened, setOpened] = useState<Opened | null>(null)
  const [isOpen, setOpen] = useState(false)
  const [isAsking, setAsking] = useState(false)

  useEffect(() => {
    // On the window, after the page's own menus have had it: they cancel the event.
    function onContextMenu(event: MouseEvent) {
      const { target: element, defaultPrevented, clientX, clientY } = event
      if (defaultPrevented || !(element instanceof Element)) return
      const target = thingAt(element)
      if (!target || holdsSelection(element)) return
      event.preventDefault()
      const link =
        element.closest<HTMLAnchorElement>("a[href]") ??
        target.elements[0].querySelector<HTMLAnchorElement>("a[href]")
      setOpened({ target, href: link?.href ?? null, x: clientX, y: clientY })
      setAsking(false)
      setOpen(true)
    }
    window.addEventListener("contextmenu", onContextMenu)
    return () => window.removeEventListener("contextmenu", onContextMenu)
  }, [])

  if (!opened) return null
  const { target, href, x, y } = opened
  const isIn = isPicked(target)
  return (
    <>
      {isOpen && <PickOutline target={target} />}
      <Menu.Root open={isOpen} onOpenChange={setOpen}>
        <MenuPopup
          aria-label={target.pick.title}
          align="start"
          anchor={{ getBoundingClientRect: () => new DOMRect(x, y, 0, 0) }}
          finalFocus={() => (isAsking ? bar.current : true)}
        >
          <MenuItem
            icon={isIn ? X : MessageSquare}
            onClick={() => {
              onToggle(target)
              setAsking(!isIn)
            }}
          >
            {isIn ? "Take it out of your message" : askLabel}
          </MenuItem>
          {href && (
            <>
              <MenuSeparator />
              <Menu.LinkItem
                href={href}
                target="_blank"
                rel="noreferrer"
                closeOnClick
                className={MENU_ROW}
              >
                <ExternalLink aria-hidden className="size-4 text-muted" />
                Open in a new tab
              </Menu.LinkItem>
              {/* Browsers leave the clipboard out on a plain http address of another machine. */}
              {navigator.clipboard && (
                <MenuItem
                  icon={Link2}
                  onClick={() => void navigator.clipboard.writeText(href)}
                >
                  Copy link
                </MenuItem>
              )}
            </>
          )}
        </MenuPopup>
      </Menu.Root>
    </>
  )
}

function holdsSelection(element: Element): boolean {
  const selection = getSelection()
  return (
    selection !== null &&
    !selection.isCollapsed &&
    selection.containsNode(element, true)
  )
}
