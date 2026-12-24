import { type ReactNode, useLayoutEffect } from "react"

export type ThemeName = "periwinkle" | "lavender"

export type ThemeMode = "dark" | "light"

export function ThemeProvider({
  theme,
  mode = "dark",
  children,
}: {
  theme: ThemeName
  mode?: ThemeMode
  children: ReactNode
}) {
  useLayoutEffect(() => {
    const { dataset } = document.documentElement
    dataset.mode = mode
    // Written when only the mode changed too: the vendored canvas engines redraw on a
    // data-theme mutation and on nothing else.
    dataset.theme = theme
  }, [theme, mode])

  return children
}
