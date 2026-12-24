import { Fold } from "./Fold"

/** Enough to fill the header's one line, since an output can be megabytes long. */
const PREVIEW_LENGTH = 200

/** What the agent printed. A command's checks read this text, so their notes refer to it. */
export function OutputFold({
  output,
  stderr,
}: {
  output: string
  stderr: string
}) {
  const hasOutput = output.trim() !== ""
  const hasStderr = stderr.trim() !== ""
  if (!hasOutput && !hasStderr) {
    return (
      <Fold title="Output" summary="No output">
        {null}
      </Fold>
    )
  }
  return (
    <Fold
      title="Output"
      summary={
        hasOutput ? (
          <span aria-hidden className="group-data-panel-open:hidden">
            {output.trim().slice(0, PREVIEW_LENGTH)}
          </span>
        ) : (
          "stderr only"
        )
      }
    >
      {/* Focusable, so that the keyboard can scroll it. */}
      <div
        role="region"
        aria-label="Output"
        tabIndex={0}
        className="max-h-100 [scrollbar-width:thin] overflow-y-auto rounded-sm border border-line px-3 py-2 font-mono text-xs leading-5 outline-ring focus-visible:outline-2"
      >
        {hasOutput ? (
          <Text>{output}</Text>
        ) : (
          <p className="text-muted">No output</p>
        )}
        {hasStderr && (
          <>
            <h4 className="mt-4 mb-1 text-muted">stderr</h4>
            <Text>{stderr}</Text>
          </>
        )}
      </div>
    </Fold>
  )
}

const Text = ({ children }: { children: string }) => (
  <pre className="font-mono break-words whitespace-pre-wrap">{children}</pre>
)
