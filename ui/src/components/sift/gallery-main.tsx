import { StrictMode, useState } from "react"
import { createRoot } from "react-dom/client"

import "@/index.css"
import { type ThemeName, ThemeProvider } from "@/components/theme-provider"
import { Button } from "@/components/ui/button"

import { Gallery } from "./Gallery"

function GalleryPage() {
  const [theme, setTheme] = useState<ThemeName>("periwinkle")
  const otherTheme = theme === "periwinkle" ? "lavender" : "periwinkle"
  return (
    <ThemeProvider theme={theme}>
      <Button
        className="fixed top-4 right-4"
        onClick={() => setTheme(otherTheme)}
      >
        Switch to {otherTheme}
      </Button>
      <Gallery />
    </ThemeProvider>
  )
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <GalleryPage />
  </StrictMode>
)
