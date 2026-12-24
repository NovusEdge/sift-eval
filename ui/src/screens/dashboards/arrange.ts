import { verticalCompactor } from "react-grid-layout/core"

export const GRID_COLUMNS = 12
export const MAX_TILE_ROWS = 20

export type Placed = { id: string; x: number; y: number; w: number; h: number }

/** The changes a tile's menu offers, for people who do not drag. */
export type Arrangement =
  "left" | "right" | "up" | "down" | "wider" | "narrower" | "taller" | "shorter"

/**
 * The tiles after one step. The same array comes back when the tile is already at the edge
 * or at its smallest or largest size.
 */
export function arrange<T extends Placed>(
  tiles: T[],
  id: string,
  step: Arrangement,
  minSize: { w: number; h: number }
): T[] {
  const tile = tiles.find((candidate) => candidate.id === id)
  if (!tile) return tiles
  const { x, w, h } = tile
  const isWithinLimits = (box: Partial<Placed>) => {
    const next = { ...tile, ...box }
    return (
      next.x >= 0 &&
      next.x + next.w <= GRID_COLUMNS &&
      next.w >= minSize.w &&
      next.h >= minSize.h &&
      next.h <= MAX_TILE_ROWS
    )
  }
  const resizedOrShifted = (box: Partial<Placed>) =>
    isWithinLimits(box) ? pack(tiles, id, box) : tiles

  switch (step) {
    case "left":
      return resizedOrShifted({ x: x - 1 })
    case "right":
      return resizedOrShifted({ x: x + 1 })
    case "wider":
      // At the right edge the tile grows to the left.
      return resizedOrShifted({
        w: w + 1,
        x: Math.min(x, GRID_COLUMNS - w - 1),
      })
    case "narrower":
      return resizedOrShifted({ w: w - 1 })
    case "taller":
      return resizedOrShifted({ h: h + 1 })
    case "shorter":
      return resizedOrShifted({ h: h - 1 })
    case "up":
    case "down":
      return pastNextTile(tiles, tile, step)
  }
}

/** Tiles float to the top, so one row up or down often changes nothing; this goes on until it does. */
function pastNextTile<T extends Placed>(
  tiles: T[],
  { id, y }: Placed,
  step: "up" | "down"
): T[] {
  const lowest = Math.max(...tiles.map((tile) => tile.y)) + 1
  const direction = step === "up" ? -1 : 1
  for (let row = y + direction; row >= 0 && row <= lowest; row += direction) {
    const moved = pack(tiles, id, { y: row })
    if (moved !== tiles) return moved
  }
  return tiles
}

/** Changes one tile and lets all of them float up. Where two want a row, the changed one gets it. */
function pack<T extends Placed>(
  tiles: T[],
  id: string,
  change: Partial<Placed>
): T[] {
  const changed = tiles.map((tile) =>
    tile.id === id ? { ...tile, ...change } : tile
  )
  const compacted = verticalCompactor.compact(
    // The compactor goes from the top down. Doubled rows leave room to put the changed tile
    // just before the others in its row, and the gaps close as the tiles float up.
    changed.map(({ id: i, x, y, w, h }) => ({
      i,
      x,
      y: 2 * y + (i === id ? 0 : 1),
      w,
      h,
    })),
    GRID_COLUMNS
  )
  return withPlaces(tiles, compacted)
}

/** The tiles at the places a grid layout gives them, or the same array when none moved. */
export function withPlaces<T extends Placed>(
  tiles: T[],
  layout: readonly { i: string; x: number; y: number; w: number; h: number }[]
): T[] {
  let hasMoved = false
  const placed = tiles.map((tile) => {
    const place = layout.find(({ i }) => i === tile.id)
    if (!place) return tile
    const { x, y, w, h } = place
    if (x === tile.x && y === tile.y && w === tile.w && h === tile.h) {
      return tile
    }
    hasMoved = true
    return { ...tile, x, y, w, h }
  })
  return hasMoved ? placed : tiles
}

/**
 * Where a new tile of this width goes: the highest place with no tile below it, then the
 * leftmost. A gap between tiles is passed over, because it may be far from the control under
 * the grid that adds one.
 */
export function freePlace(
  tiles: readonly Placed[],
  width: number
): { x: number; y: number } {
  const places = Array.from({ length: GRID_COLUMNS - width + 1 }, (_, x) => {
    const above = tiles.filter(
      (tile) => x < tile.x + tile.w && tile.x < x + width
    )
    return { x, y: Math.max(0, ...above.map(({ y, h }) => y + h)) }
  })
  return places.reduce((best, place) => (place.y < best.y ? place : best))
}
