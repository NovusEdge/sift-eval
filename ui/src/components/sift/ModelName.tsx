import { modelParts } from "./modelProvider"

// As addresses, so that a mark can be a mask and take the text's colour.
const MARK_ADDRESSES = import.meta.glob<string>("./providers/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
})

/** A model's name, with its provider's mark in place of the provider's name. */
export function ModelName({ model }: { model: string }) {
  const { provider, mark, name } = modelParts(model)
  const address = mark && MARK_ADDRESSES[`./providers/${mark}.svg`]
  if (!address) return <span>{model}</span>
  return (
    <span title={model} className="inline-flex items-center gap-2">
      <span
        role="img"
        aria-label={provider ?? undefined}
        style={{ maskImage: `url("${address}")` }}
        className="size-4 shrink-0 bg-current mask-contain mask-center mask-no-repeat"
      />
      {name}
    </span>
  )
}
