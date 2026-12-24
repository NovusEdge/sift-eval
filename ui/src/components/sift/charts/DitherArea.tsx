import { useLayoutEffect, useRef } from "react"

import { CELL, paintColumn } from "@/components/dither-kit/dither-paint"
import { type DitherColor, usePalette } from "@/components/dither-kit/palette"
import { cn } from "@/lib/utils"

/**
 * The kit's gradient area under a line of points, in px, from the first to the last of them.
 * Painted once: a kit chart root per lane would run one animation loop for each.
 */
export function DitherArea({
  points,
  width,
  height,
  floor,
  color,
  className,
}: {
  className?: string
  /** Left to right. */
  points: { x: number; y: number }[]
  width: number
  height: number
  /** Where the area stands, in px from the top. */
  floor: number
  color: DitherColor
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const seed = usePalette()[color]

  useLayoutEffect(() => {
    const canvas = canvasRef.current
    const context = canvas?.getContext("2d")
    const cols = Math.round(width / CELL)
    const rows = Math.round(height / CELL)
    if (!canvas || !context || cols <= 0 || rows <= 0) return
    canvas.width = cols
    canvas.height = rows
    const image = context.createImageData(cols, rows)
    let next = 1
    for (let column = 0; column < cols; column++) {
      const x = column * CELL
      while (next < points.length - 1 && points[next].x < x) next++
      const from = points[next - 1]
      const to = points[next]
      if (!from || !to || x < points[0].x || x > to.x) continue
      const y = from.y + ((to.y - from.y) * (x - from.x)) / (to.x - from.x)
      paintColumn(image, column, y / CELL, floor / CELL, seed, {
        variant: "gradient",
        intensity: 0,
        dim: 1,
        stacked: false,
      })
    }
    context.putImageData(image, 0, 0)
  }, [points, width, height, floor, seed])

  return (
    <canvas
      ref={canvasRef}
      aria-hidden
      className={cn("absolute top-0 left-0", className)}
      style={{ width, height, imageRendering: "pixelated" }}
    />
  )
}
