import { cn } from "@/lib/utils"

import { modelParts, programMark } from "./modelProvider"

// As addresses, so that a mark can be a mask and take the text's colour.
const MARK_ADDRESSES = import.meta.glob<string>("./providers/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
})

const addressOf = (mark: string | null) =>
  mark ? MARK_ADDRESSES[`./providers/${mark}.svg`] : undefined

function Mark({
  address,
  label,
  className,
}: {
  address: string
  label: string
  className: string
}) {
  return (
    <span
      role="img"
      aria-label={label}
      style={{ maskImage: `url("${address}")` }}
      className={cn(
        "shrink-0 bg-current mask-contain mask-center mask-no-repeat",
        className
      )}
    />
  )
}

/** A model's name, with its provider's mark in place of the provider's name. */
export function ModelName({ model }: { model: string }) {
  const { provider, mark, name } = modelParts(model)
  const address = addressOf(mark)
  if (!address || !provider) return <span>{model}</span>
  return (
    <span title={model} className="inline-flex items-center gap-2">
      <Mark address={address} label={provider} className="size-4" />
      {name}
    </span>
  )
}

/** An agent program: its maker's mark in place of its name, or the name when it has none. */
export function ProgramName({ program }: { program: string }) {
  const address = addressOf(programMark(program))
  if (!address) return <span>{program}</span>
  return (
    <span title={program} className="inline-flex align-middle">
      <Mark address={address} label={program} className="size-5" />
    </span>
  )
}
