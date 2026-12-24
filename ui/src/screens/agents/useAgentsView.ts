import { announceStoredText, textStore, useStoredText } from "@/lib/settings"

export type AgentsView = "grid" | "list"

// Its own key: `Settings` holds what the Settings screen offers, and this switch is not there.
const store = textStore("sift.agents.view", () => localStorage)

export function useAgentsView() {
  const view: AgentsView = useStoredText(store) === "grid" ? "grid" : "list"
  function choose(next: AgentsView) {
    store.write(next)
    announceStoredText()
  }
  return [view, choose] as const
}
