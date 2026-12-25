import "react-grid-layout/css/styles.css"

import { type ReactNode, useMemo } from "react"
import ReactGridLayout, {
  type Layout,
  useContainerWidth,
} from "react-grid-layout"

import type { CardPlace } from "@/lib/cardViews"

import { GRID_COLUMNS, MAX_TILE_ROWS, withPlaces } from "../dashboards/arrange"

const ROW_HEIGHT = 40
const GAP = 16
/** Below this the columns are too narrow for any card, so the cards are stacked. */
const NARROWEST_GRID = 720

const GRID_CONFIG = {
  cols: GRID_COLUMNS,
  rowHeight: ROW_HEIGHT,
  margin: [GAP, GAP] as [number, number],
  containerPadding: [0, 0] as [number, number],
}
// Within the card, because events from a dialog reach the grid through React's tree and the
// dialog has a header too.
const DRAG_CONFIG = {
  handle: "[data-card] header",
  cancel: "button, a, input",
}
const RESIZE_CONFIG = {
  handleComponent: (axis: string, ref: React.Ref<HTMLElement>) => (
    <span
      ref={ref}
      title="Drag to resize"
      aria-hidden
      className={`react-resizable-handle react-resizable-handle-${axis} after:border-muted!`}
    />
  ),
}

export type Card = {
  /** The id of its place. */
  id: string
  /** The smallest size, in columns and rows, at which its chart can still be read. */
  min: { w: number; h: number }
  content: ReactNode
}

/**
 * Cards a pointer can drag by their header and resize from their corner. There are no keys
 * for either: they keep `cards`' order, which is the tab order whatever the places are.
 */
export function CardGrid({
  cards,
  places,
  onPlacesChange,
}: {
  cards: Card[]
  places: readonly CardPlace[]
  onPlacesChange: (places: readonly CardPlace[]) => void
}) {
  const { width, containerRef, mounted } = useContainerWidth({
    // Otherwise the cards start at a width of 1280px and slide into place.
    measureBeforeMount: true,
  })
  const layout = useMemo(
    () =>
      cards.flatMap(({ id, min }) => {
        const place = places.find((each) => each.id === id)
        if (!place) return []
        const { x, y, w, h } = place
        const limits = { minW: min.w, minH: min.h, maxH: MAX_TILE_ROWS }
        return { i: id, x, y, w, h, ...limits }
      }),
    [cards, places]
  )

  function save(dropped: Layout) {
    const next = withPlaces([...places], dropped)
    if (next.some((place, index) => place !== places[index])) {
      onPlacesChange(next)
    }
  }

  return (
    <div
      ref={containerRef}
      // The library's stylesheet has no layer, so only important utilities override it.
      className="shrink-0 motion-reduce:[&_.react-grid-item]:transition-none! motion-reduce:[&_.react-grid-layout]:transition-none! [&_.react-grid-placeholder]:rounded-xl [&_.react-grid-placeholder]:bg-accent!"
    >
      {mounted && width < NARROWEST_GRID && (
        <div className="flex flex-col gap-4">
          {cards.map(({ id, min, content }) => (
            <div
              key={id}
              style={{
                height:
                  (places.find((place) => place.id === id)?.h ?? min.h) *
                    (ROW_HEIGHT + GAP) -
                  GAP,
              }}
              className="*:h-full"
            >
              {content}
            </div>
          ))}
        </div>
      )}
      {mounted && width >= NARROWEST_GRID && (
        <ReactGridLayout
          width={width}
          layout={layout}
          gridConfig={GRID_CONFIG}
          dragConfig={DRAG_CONFIG}
          resizeConfig={RESIZE_CONFIG}
          onDragStop={save}
          onResizeStop={save}
        >
          {cards.map(({ id, content }) => (
            <div
              key={id}
              data-card={id}
              // Raised, so that a readout can reach over the cards after this one.
              className="*:h-full focus-within:z-10 hover:z-10 [&_header]:cursor-grab"
            >
              {content}
            </div>
          ))}
        </ReactGridLayout>
      )}
    </div>
  )
}
