import { resolve } from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // `sift serve` compares Origin with Host; a plain string target would set changeOrigin.
    proxy: {
      "/api": {
        target: process.env.SIFT_URL || "http://127.0.0.1:7438",
        changeOrigin: false,
      },
    },
  },
  resolve: {
    alias: {
      "@": resolve(import.meta.dirname, "./src"),
    },
  },
})
