import { Moon } from "@/components/fabricui/moon"
import { useSettings } from "@/lib/settings"

/** An eval's mark where nothing is loading. The name beside it is what gets read out. */
export function EvalMoon({ size = 28 }: { size?: number }) {
  const { settings } = useSettings()
  return (
    <span aria-hidden className="flex shrink-0">
      {/* It caches its colours, so a change of mode needs a new one. */}
      <Moon key={settings.mode} size={size} state="idle" label="eval" />
    </span>
  )
}
