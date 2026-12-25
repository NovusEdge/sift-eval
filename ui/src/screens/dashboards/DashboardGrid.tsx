import "react-grid-layout/css/styles.css"

import { useMemo, useRef } from "react"
import ReactGridLayout, {
  type Layout,
  useContainerWidth,
} from "react-grid-layout"

import {
  arrange,
  type Arrangement,
  GRID_COLUMNS,
  MAX_TILE_ROWS,
  withPlaces,
} from "./arrange"
import type { DashboardData } from "./ChartView"
import { DashboardTile, tileTitle } from "./DashboardTile"
import { type DashboardTile as SavedTile, minTileSize } from "./savedDashboards"
import { TileGrip, TileMenu } from "./TileMenu"

/** Two rows and the gap between them are as high as a config tile on Overview. */
export const ROW_HEIGHT = 66
export const GAP = 16

const GRID_CONFIG = {
  cols: GRID_COLUMNS,
  rowHeight: ROW_HEIGHT,
  margin: [GAP, GAP] as [number, number],
  containerPadding: [0, 0] as [number, number],
}
// Within the tile, because events from a dialog reach the grid through React's tree and the
// dialog has a header too. The grip is named apart: on a config tile it is in no header.
const DRAG_CONFIG = {
  handle: "[data-tile] header, [data-tile] [data-grip]",
  cancel: "button:not([data-grip])",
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

export function DashboardGrid({
  tiles,
  data,
  onTilesChange,
  onEdit,
  onRemove,
}: {
  tiles: SavedTile[]
  data: DashboardData
  /** After a tile moved or changed size. `moved` is that tile, as it is now. */
  onTilesChange: (tiles: SavedTile[], moved: SavedTile) => void
  onEdit: (tile: SavedTile) => void
  onRemove: (tile: SavedTile) => void
}) {
  const { width, containerRef, mounted } = useContainerWidth({
    // Otherwise the tiles start at a width of 1280px and slide into place.
    measureBeforeMount: true,
  })
  const layout = useMemo(
    () =>
      tiles.map(({ id, x, y, w, h, content }) => {
        const min = minTileSize(content)
        const limits = { minW: min.w, minH: min.h, maxH: MAX_TILE_ROWS }
        return { i: id, x, y, w, h, ...limits }
      }),
    [tiles]
  )

  function change(next: SavedTile[], id: string) {
    if (next !== tiles)
      onTilesChange(
        next,
        next.find((t) => t.id === id)!
      )
  }
  const hasDraggedRef = useRef(false)
  const savePlaces = (dropped: Layout, item: { i: string } | null) =>
    item && change(withPlaces(tiles, dropped), item.i)

  return (
    <div
      ref={containerRef}
      // The library's stylesheet has no layer, so only important utilities override it.
      className="motion-reduce:[&_.react-grid-item]:transition-none! motion-reduce:[&_.react-grid-layout]:transition-none! [&_.react-grid-placeholder]:rounded-xl [&_.react-grid-placeholder]:bg-accent!"
    >
      {mounted && (
        <ReactGridLayout
          width={width}
          layout={layout}
          gridConfig={GRID_CONFIG}
          dragConfig={DRAG_CONFIG}
          resizeConfig={RESIZE_CONFIG}
          onDragStart={() => {
            hasDraggedRef.current = true
          }}
          onDragStop={savePlaces}
          onResizeStop={savePlaces}
        >
          {tiles.map((tile) => {
            const { id, content } = tile
            const actionOf = (step: Arrangement) => {
              const next = arrange(tiles, id, step, minTileSize(content))
              return next === tiles ? null : () => change(next, id)
            }
            return (
              <div
                key={id}
                data-tile={id}
                // Raised, so that a readout can reach over the tiles after this one.
                className="focus-within:z-10 hover:z-10 [&_header]:cursor-grab"
              >
                <TileMenu
                  title={tileTitle(content)}
                  onEdit={
                    content.kind === "chart" ? () => onEdit(tile) : undefined
                  }
                  actionOf={actionOf}
                  onRemove={() => onRemove(tile)}
                >
                  <DashboardTile
                    content={content}
                    data={data}
                    menu={
                      <TileGrip
                        title={tileTitle(content)}
                        hasDraggedRef={hasDraggedRef}
                      />
                    }
                  />
                </TileMenu>
              </div>
            )
          })}
        </ReactGridLayout>
      )}
    </div>
  )
}
