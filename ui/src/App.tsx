import { useState } from "react"
import { Agentation } from "agentation"

import { cn } from "@/lib/utils"

import { UndecidedList } from "./undecided"

const VARIANTS = {
  a: { label: "A · Decide here", canSave: true },
  b: { label: "B · Read only", canSave: false },
}
type VariantKey = keyof typeof VARIANTS

function variantFromUrl(): VariantKey {
  const key = new URLSearchParams(location.search).get("variant")
  return key && key in VARIANTS ? (key as VariantKey) : "a"
}

export function App() {
  const [active, setActive] = useState(variantFromUrl)

  function show(key: VariantKey) {
    // The URL carries the variant so an annotation records which one it is about.
    history.replaceState(null, "", `?variant=${key}`)
    setActive(key)
  }

  return (
    <>
      <UndecidedList key={active} canSave={VARIANTS[active].canSave} />
      <div className="fixed bottom-4 left-1/2 z-50 flex -translate-x-1/2 gap-1 rounded-full border bg-background p-1 shadow-md">
        {(Object.keys(VARIANTS) as VariantKey[]).map((key) => (
          <button
            key={key}
            type="button"
            onClick={() => show(key)}
            className={cn(
              "rounded-full px-3 py-1 text-sm",
              key === active && "bg-foreground text-background"
            )}
          >
            {VARIANTS[key].label}
          </button>
        ))}
      </div>
      {import.meta.env.DEV && <Agentation endpoint="http://localhost:4747" />}
    </>
  )
}

export default App
