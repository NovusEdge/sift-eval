import { useSyncExternalStore } from "react"

export type Rgb = [number, number, number]

export type Seed = { fill: Rgb; line: Rgb; star: Rgb }

const TOKEN_OF = {
  accent: "--color-accent",
  silver: "--color-series-silver",
  cyan: "--color-series-cyan",
  pink: "--color-series-pink",
  // No-data: a muted grey so empty metrics read as "nothing here".
  grey: "--color-muted",
  pass: "--color-pass",
  fail: "--color-fail",
  undecided: "--color-undecided",
} as const

/** `pass`, `fail` and `undecided` are reserved for verdicts; series use the rest. */
export type DitherColor = keyof typeof TOKEN_OF

export type Palette = Record<DitherColor, Seed>

// Painting a pixel reads any CSS colour; the CSS minifier may rewrite a hex
// token to a shorter form, so parsing the text would break in the build only.
function cssColorToRgb(pixel: CanvasRenderingContext2D, color: string): Rgb {
  pixel.fillStyle = color
  pixel.fillRect(0, 0, 1, 1)
  const [r, g, b] = pixel.getImageData(0, 0, 1, 1).data
  return [r, g, b]
}

const mix = (color: Rgb, toward: number, amount: number) =>
  color.map((channel) => channel + (toward - channel) * amount) as Rgb

function resolvePalette(): Palette {
  const styles = getComputedStyle(document.documentElement)
  const pixel = document
    .createElement("canvas")
    .getContext("2d", { willReadFrequently: true })!
  // A dot's rim and core stand out from the surface: toward white on dark, black on light.
  const toward = document.documentElement.dataset.mode === "light" ? 0 : 255
  const seeds = Object.entries(TOKEN_OF).map(([name, token]) => {
    const color = styles.getPropertyValue(token)
    // The canvas ignores an empty fillStyle and would repeat the previous colour.
    if (!color) throw new Error(`Chart colour token ${token} is not defined`)
    const fill = cssColorToRgb(pixel, color)
    const line = mix(fill, toward, 0.5)
    return [name, { fill, line, star: mix(fill, toward, 0.75) }]
  })
  return Object.fromEntries(seeds) as Palette
}

let cached: { theme: string; palette: Palette } | undefined

// Returns the same object until the theme changes, which useSyncExternalStore
// requires and which lets the paint loops detect a change by identity.
function currentPalette(): Palette {
  const { dataset } = document.documentElement
  const theme = `${dataset.theme} ${dataset.mode}`
  if (!cached || cached.theme !== theme) {
    cached = { theme, palette: resolvePalette() }
  }
  return cached.palette
}

function subscribeToTheme(onChange: () => void) {
  const observer = new MutationObserver(onChange)
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme", "data-mode"],
  })
  return () => observer.disconnect()
}

/** The chart colours of the active theme and mode; re-renders when either changes. */
export const usePalette = () =>
  useSyncExternalStore(subscribeToTheme, currentPalette)

export const rgb = ([r, g, b]: Rgb, k = 1, a = 1) =>
  `rgba(${Math.round(r * k)},${Math.round(g * k)},${Math.round(b * k)},${a})`
