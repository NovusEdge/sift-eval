import { useState } from "react"

import { textStore } from "@/lib/settings"

export type AgentsView = "grid" | "list"

// Its own key: `Settings` holds what the Settings screen offers, and this switch is not there.
const store = textStore("sift.agents.view", () => localStorage)

export function useAgentsView() {
  const [view, setView] = useState<AgentsView>(() =>
    store.read() === "grid" ? "grid" : "list"
  )
  function choose(next: AgentsView) {
    store.write(next)
    setView(next)
  }
  return [view, choose] as const
}
