import { Check, Copy, X } from "lucide-react"
import { useEffect, useState } from "react"

import { SymbolButton } from "@/components/sift/SymbolButton"

const RESULT_SHOWN_MS = 1500

export function CopyIdButton({ id }: { id: string }) {
  const [result, setResult] = useState<"copied" | "failed" | null>(null)

  useEffect(() => {
    if (!result) return
    const timer = setTimeout(() => setResult(null), RESULT_SHOWN_MS)
    return () => clearTimeout(timer)
  }, [result])

  async function copy() {
    try {
      // Browsers leave the clipboard out on a plain http address other than localhost.
      await navigator.clipboard.writeText(id)
      setResult("copied")
    } catch {
      setResult("failed")
    }
  }

  if (result === "copied") {
    return (
      <SymbolButton label={`Copied ${id}`} onClick={copy}>
        <Check aria-hidden />
      </SymbolButton>
    )
  }
  if (result === "failed") {
    return (
      <SymbolButton label={`Could not copy ${id}`} onClick={copy}>
        <X aria-hidden />
      </SymbolButton>
    )
  }
  return (
    <SymbolButton label={`Copy agent id ${id}`} onClick={copy}>
      <Copy aria-hidden />
    </SymbolButton>
  )
}
