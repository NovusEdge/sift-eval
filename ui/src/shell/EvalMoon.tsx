import { Moon } from "@/components/fabricui/moon"
import { useSettings } from "@/lib/settings"

/** An eval's mark. The name or figure beside it is what gets read out. */
export function EvalMoon({
  size = 28,
  isWorking = false,
}: {
  size?: number
  /** While one of its batches runs. */
  isWorking?: boolean
}) {
  const { settings } = useSettings()
  return (
    <span aria-hidden className="flex shrink-0">
      {/* It caches its colours, so a change of mode needs a new one. */}
      <Moon
        key={settings.mode}
        size={size}
        state={isWorking ? "searching" : "idle"}
        label="eval"
      />
    </span>
  )
}
