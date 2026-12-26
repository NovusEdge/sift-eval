import { Menu } from "@base-ui/react/menu"

import { MenuItem, MenuPopup } from "@/components/sift/ContextMenuParts"

import type { CardKind } from "./canvasDoc"
import { KIND_KEY } from "./canvasEdits"
import { KIND_OF } from "./cardKinds"

const GROUPS: { label: string; kinds: CardKind[] }[] = [
  {
    label: "Steps",
    kinds: ["task", "config", "check", "judge", "branch", "verdict_rule"],
  },
  {
    label: "Data to link into a step",
    kinds: ["dataset", "files", "workspace", "trial"],
  },
  { label: "Words for the agent", kinds: ["instruction", "intent"] },
]

/** Open while it has an `anchor`, the button it opens beside. */
export function AddMenu({
  anchor,
  onClose,
  onAdd,
}: {
  anchor: Element | null
  onClose: () => void
  onAdd: (kind: CardKind) => void
}) {
  return (
    <Menu.Root
      open={anchor !== null}
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose()
      }}
    >
      <MenuPopup
        aria-label="Add a card"
        anchor={anchor}
        side="right"
        align="start"
      >
        {GROUPS.map(({ label, kinds }) => (
          <Menu.Group key={label} className="flex flex-col">
            <Menu.GroupLabel className="px-2.5 py-1 text-xs text-muted">
              {label}
            </Menu.GroupLabel>
            {kinds.map((kind) => (
              <MenuItem
                key={kind}
                icon={KIND_OF[kind].icon}
                onClick={() => onAdd(kind)}
              >
                {KIND_OF[kind].label}
                <span className="ml-auto pl-4 font-mono text-muted">
                  {KIND_KEY[kind]}
                </span>
              </MenuItem>
            ))}
          </Menu.Group>
        ))}
      </MenuPopup>
    </Menu.Root>
  )
}
