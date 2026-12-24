import { Menu } from "@base-ui/react/menu"
import { Ellipsis } from "lucide-react"
import type { ComponentProps } from "react"

import { SymbolButton } from "@/components/sift/SymbolButton"

import type { Arrangement } from "./arrange"

const STEPS: { step: Arrangement; label: string }[] = [
  { step: "left", label: "Move left" },
  { step: "right", label: "Move right" },
  { step: "up", label: "Move up" },
  { step: "down", label: "Move down" },
  { step: "wider", label: "Make wider" },
  { step: "narrower", label: "Make narrower" },
  { step: "taller", label: "Make taller" },
  { step: "shorter", label: "Make shorter" },
]

type ArrangeActions = {
  /** What a step does, or null when the tile is at an edge or a size limit. */
  actionOf: (step: Arrangement) => (() => void) | null
}

/** What can be done to a tile, including by keyboard what dragging does with a pointer. */
export function TileMenu({
  title,
  onEdit,
  onRemove,
  actionOf,
}: ArrangeActions & {
  title: string
  /** Left out for a tile the chart builder cannot make. */
  onEdit?: () => void
  onRemove: () => void
}) {
  return (
    <Menu.Root>
      <Menu.Trigger
        render={
          <SymbolButton
            size="small"
            label={`${onEdit ? "Edit, move" : "Move"} or remove ${title}`}
            children={<Ellipsis />}
          />
        }
      />
      <Menu.Portal>
        <Menu.Positioner sideOffset={4} align="end" className="z-50">
          <Menu.Popup className="flex max-h-(--available-height) min-w-40 flex-col overflow-y-auto rounded-sm border border-line bg-raised p-1 text-sm text-text outline-none">
            {onEdit && <Item onClick={onEdit}>Edit chart</Item>}
            <ArrangeItems actionOf={actionOf} />
            <Item onClick={onRemove}>Remove</Item>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  )
}

/** Apart from the menu, so that the steps are worked out only while it is open. */
function ArrangeItems({ actionOf }: ArrangeActions) {
  return STEPS.map(({ step, label }) => {
    const action = actionOf(step)
    return (
      // The menu stays open, since a tile usually goes more than one step.
      <Item
        key={step}
        closeOnClick={false}
        disabled={!action}
        onClick={() => action?.()}
      >
        {label}
      </Item>
    )
  })
}

const Item = (props: ComponentProps<typeof Menu.Item>) => (
  <Menu.Item
    className="cursor-pointer rounded-sm px-3 py-1.5 outline-none data-highlighted:bg-line data-disabled:cursor-default data-disabled:text-muted"
    {...props}
  />
)
