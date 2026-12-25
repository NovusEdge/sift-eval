import { useLayoutEffect, useRef } from "react"
import type { AreaVariant } from "./chart-context"
import { CELL, paintColumn } from "./dither-paint"
import { cn } from "./lib"
import { type DitherColor, usePalette } from "./palette"
import { useChartDimensions } from "./use-chart-dimensions"

/**
 * One horizontal dithered bar that fills its box to `share` of the width. `<BarChart />`
 * stands its bars up, and rows of names and figures need them lying down. The fill is
 * `paintColumn`'s, turned a quarter: dense at the start and fading to the outlined end.
 */
export function BarAcross({
  share,
  color,
  variant = "gradient",
  className,
}: {
  /** From 0 to 1. */
  share: number
  color: DitherColor
  variant?: AreaVariant
  /** Sets the height. */
  className?: string
}) {
  const { ref, size } = useChartDimensions<HTMLDivElement>()
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const seed = usePalette()[color]

  useLayoutEffect(() => {
    const canvas = canvasRef.current
    const context = canvas?.getContext("2d")
    const long = Math.round(size.width / CELL)
    const thick = Math.round(size.height / CELL)
    if (!canvas || !context || long <= 0 || thick <= 0) return
    canvas.width = long
    canvas.height = thick
    const length = Math.round(Math.min(1, Math.max(0, share)) * long)
    if (length === 0) return
    // Painted as columns, then turned: a column's floor becomes the bar's start.
    const upright = context.createImageData(thick, long)
    for (let x = 0; x < thick; x++) {
      paintColumn(upright, x, long - length, long, seed, {
        variant,
        intensity: 0,
        dim: 1,
        stacked: true,
      })
    }
    const lying = context.createImageData(long, thick)
    for (let y = 0; y < long; y++) {
      for (let x = 0; x < thick; x++) {
        const from = (y * thick + x) * 4
        const to = (x * long + (long - 1 - y)) * 4
        lying.data.set(upright.data.subarray(from, from + 4), to)
      }
    }
    context.putImageData(lying, 0, 0)
  }, [size.width, size.height, share, seed, variant])

  return (
    <div
      ref={ref}
      aria-hidden
      className={cn("h-2 w-full overflow-hidden rounded-xs", className)}
    >
      <canvas
        ref={canvasRef}
        className="block size-full"
        style={{ imageRendering: "pixelated" }}
      />
    </div>
  )
}
