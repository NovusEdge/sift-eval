import { type ReactNode, useLayoutEffect } from "react"

export type ThemeName = "periwinkle" | "lavender"

export function ThemeProvider({
  theme,
  children,
}: {
  theme: ThemeName
  children: ReactNode
}) {
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  return children
}
