import { Copy } from "lucide-react"
import { Fragment } from "react"

import { SymbolButton } from "./SymbolButton"

/** A command or a path, as text to copy. */
export function CopyText({
  text,
  shown = text,
}: {
  text: string
  /** Printed in place of a text too long for its box. Copy gives the whole of `text`. */
  shown?: string
}) {
  return (
    <div className="flex items-start gap-2 rounded-lg bg-raised py-1 pr-1 pl-3">
      {/* A long path breaks after a separator, never inside a name. */}
      <code
        title={text}
        className="min-w-0 flex-1 py-1 font-mono text-xs leading-5 break-words"
      >
        {shown.split(/(?<=[\\/])/).map((part, index) => (
          <Fragment key={index}>
            {part}
            <wbr />
          </Fragment>
        ))}
      </code>
      <SymbolButton
        size="small"
        label="Copy"
        onClick={() => navigator.clipboard?.writeText(text)}
      >
        <Copy />
      </SymbolButton>
    </div>
  )
}
