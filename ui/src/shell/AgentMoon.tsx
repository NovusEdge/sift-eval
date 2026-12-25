import { Moon } from "@/components/fabricui/moon"
import { useSettings } from "@/lib/settings"

/** The mark of a connected agent, moving while the agent works. */
export function AgentMoon({ isWorking }: { isWorking: boolean }) {
  const { settings } = useSettings()
  return (
    <span aria-hidden className="flex shrink-0">
      {/* It caches its colours, so a change of mode needs a new one. */}
      <Moon
        key={settings.mode}
        size={20}
        state={isWorking ? "thinking" : "idle"}
      />
    </span>
  )
}
